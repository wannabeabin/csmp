"""视图层公共组件：数据范围 mixin、操作日志、Excel 导出、文件上传下载"""

from drf_spectacular.utils import extend_schema, OpenApiTypes
from datetime import datetime
from django.core.cache import cache
from django.db import transaction
from django.db.models import Sum, Count, Q
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from django.http import HttpResponse, FileResponse, Http404
from django.conf import settings
from urllib.parse import quote
import json
import logging
import os
import posixpath
import uuid

from ..models import (
    BusinessPartner,
    BikeContract,
    BikeProject,
    BikeProjectFile,
    BikeProjectInvestment,
    BikeSettlement,
    CarContract,
    CarProject,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    MiscRecord,
    OperationLog,
)
from ..serializers import (
    BikeContractSerializer,
    BikeProjectFileSerializer,
    BikeProjectInvestmentSerializer,
    BikeProjectSerializer,
    BikeSettlementSerializer,
    BusinessPartnerSerializer,
    CarContractSerializer,
    CarProjectFileSerializer,
    CarProjectInvestmentSerializer,
    CarProjectSerializer,
    CarSettlementSerializer,
    ContractBatchCreateSerializer,
    ContractBatchUpdateSerializer,
    MiscRecordSerializer,
    OperationLogSerializer,
)
from ..permissions import HasModelPermission, user_has_perm

logger = logging.getLogger(__name__)

# 单次导出的行数上限：openpyxl 会把整张表放在内存里，几十万行足以
# 让 worker 被 OOM 杀掉。超过上限时返回 400，让用户先缩小筛选范围。
MAX_EXPORT_ROWS = 50000


def excel_text(value):
    """把文本转成安全的 Excel 单元格内容

    openpyxl 会把以 = 开头的字符串写成真正的公式（data_type='f'），
    用户可控的备注、名称里写入 =HYPERLINK(...) 会在管理员打开导出表时
    执行；+ - @ 开头的值在部分表格软件里也会被当作公式起手符。
    前置单引号强制按文本展示。
    """
    text = str(value)
    if text.startswith(('=', '+', '-', '@')):
        return "'" + text
    return text


# 允许上传的附件类型。刻意排除 html/svg/js 等可被浏览器执行的类型：
# 若生产环境用 Nginx 托管 /media/，上传 .html 会形成同源 XSS，进而窃取 Token。
ALLOWED_UPLOAD_EXTENSIONS = {
    '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
    '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.tif', '.tiff',
    '.txt', '.csv', '.zip', '.rar', '.7z', '.dwg', '.dxf',
}


def _check_upload_ext(filename):
    """返回 (扩展名, 是否允许)"""
    ext = os.path.splitext(filename or '')[1].lower()
    return ext, ext in ALLOWED_UPLOAD_EXTENSIONS


class ScopedQuerysetMixin:
    """按角色的数据范围裁剪查询集

    读操作按 view 范围，写操作按 create/update/delete 各自的范围，
    这样「能看全部、但只能改自己的」也能准确表达。
    """

    def get_queryset(self):
        queryset = super().get_queryset()
        module = getattr(self, 'PERM_MODULE', None)
        if not module:
            return queryset

        from ..permissions import resolve_action
        from ..scoping import scope_queryset

        action = resolve_action(self.request, self)
        return scope_queryset(queryset, self.request.user, module, action)


class AmountSummaryMixin:
    """列表接口附带「筛选后全量」金额合计

    前端拿当前页数据相加，会把某一页的合计当成总额（翻页数字就变），
    所以合计必须由后端对筛选后的整个查询集聚合。
    """

    SUMMARY_AMOUNT_FIELD = 'amount'
    # 有「是否已付」布尔字段时，额外给出已付/未付小计
    SUMMARY_PAID_FIELD = None

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            response = self.get_paginated_response(serializer.data)
        else:
            serializer = self.get_serializer(queryset, many=True)
            response = Response(serializer.data)

        field = self.SUMMARY_AMOUNT_FIELD
        aggregate_kwargs = {'total_amount': Sum(field)}
        if self.SUMMARY_PAID_FIELD:
            aggregate_kwargs['paid_amount'] = Sum(field, filter=Q(**{self.SUMMARY_PAID_FIELD: True}))
            aggregate_kwargs['unpaid_amount'] = Sum(field, filter=Q(**{self.SUMMARY_PAID_FIELD: False}))

        aggregate = queryset.aggregate(**aggregate_kwargs)
        summary = {'count': queryset.count()}
        summary.update({key: float(value or 0) for key, value in aggregate.items()})

        # 分页响应是 dict；未分页时是 list，此时不附加摘要，前端自行回退
        if isinstance(response.data, dict):
            response.data['summary'] = summary
        return response


class ExcelExportMixin:
    """把当前查询结果导出为 Excel

    依赖子类的 EXPORT_COLUMNS（字段名, 表头）与 EXPORT_FILENAME。
    只读视图也可复用，避免每个类各写一份导出实现。
    """

    # 需要以数值写入 Excel 的列：金额、数量这类列若写成文本，
    # 用户拿到表后无法直接求和，等于把汇总又推回给人工。
    EXPORT_NUMERIC_FIELDS = ()

    @action(detail=False, methods=['get'], url_path='export-excel')
    def export_excel(self, request):
        """导出当前查询结果为 Excel — 使用与 list 相同的过滤/搜索/排序逻辑"""
        import io
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from urllib.parse import quote

        # 检查导出权限：全局开关 + 模块动作，与 /export/ 旧接口同口径。
        # 只查全局开关的话，「只有日志导出权」的用户能对任何业务线点导出，
        # 虽有数据范围兜底（空集），报 403 比导出一张空表更明确。
        if not user_has_perm(request.user, 'can_export'):
            return Response({'error': '没有导出权限'}, status=status.HTTP_403_FORBIDDEN)
        module = getattr(self, 'PERM_MODULE', None)
        if module:
            from ..rbac import has_action
            if not has_action(request.user, module, 'export'):
                return Response(
                    {'error': '没有该业务线的导出权限'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            # 导出范围不能宽于查看范围：只给 export=all、view=own 的角色
            # 否则能导出全表（含银行账号），列表里却只看得到本人数据
            if not has_action(request.user, module, 'view'):
                return Response(
                    {'error': '没有该业务线的查看权限'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # 获取过滤后的查询集（与 list 使用相同的过滤逻辑）
        queryset = self.filter_queryset(self.get_queryset())
        if module:
            from ..scoping import scope_queryset
            # get_queryset() 按 export 范围裁剪过，这里再按 view 范围收一次
            queryset = scope_queryset(queryset, request.user, module, 'view')

        # 序列化数据
        total = queryset.count()
        if total > MAX_EXPORT_ROWS:
            return Response(
                {'error': (
                    f'本次导出 {total} 行，超过单次上限 {MAX_EXPORT_ROWS} 行；'
                    '请缩小筛选范围后重试'
                )},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = self.get_serializer(queryset, many=True)
        data = serializer.data

        # 生成 Excel
        wb = Workbook()
        ws = wb.active
        ws.title = '数据导出'

        # 写表头
        headers = [col[1] for col in self.EXPORT_COLUMNS]
        ws.append(headers)

        # 写数据
        for row_data in data:
            row = []
            for field_name, _ in self.EXPORT_COLUMNS:
                val = row_data.get(field_name, '')
                if val is None:
                    val = ''
                elif isinstance(val, bool):
                    val = '是' if val else '否'
                elif isinstance(val, datetime):
                    # openpyxl 不接受带时区的 datetime，转本地时区后去掉 tzinfo
                    val = timezone.localtime(val).replace(tzinfo=None) if timezone.is_aware(val) else val
                elif field_name in self.EXPORT_NUMERIC_FIELDS and str(val).strip():
                    try:
                        val = float(val)
                    except (TypeError, ValueError):
                        val = excel_text(val)
                else:
                    val = excel_text(val)
                row.append(val)
            ws.append(row)

        # 表头样式
        header_font = Font(bold=True, color='FFFFFF')
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        for col in range(1, len(self.EXPORT_COLUMNS) + 1):
            cell = ws.cell(row=1, column=col)
            cell.font = header_font
            cell.fill = header_fill
            ws.column_dimensions[cell.column_letter].width = 18

        # 写入响应
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        today = timezone.localdate().strftime('%Y%m%d')
        filename = f'{self.EXPORT_FILENAME}_{today}.xlsx'
        encoded = quote(filename)

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f"attachment; filename*=UTF-8''{encoded}"
        return response
# ============================================================
# 项目（小区）ViewSet 基类
# ============================================================


class OperationLogMixin(ExcelExportMixin):
    """自动记录操作日志的 Mixin，覆盖 create/update/destroy/upload_file/download_file"""

    LOG_TABLE_NAME = ''  # 子类覆盖
    LOG_DESC_FIELDS = []  # 用于生成 record_desc 的字段

    def _get_desc(self, instance):
        """从实例生成可读描述"""
        parts = []
        for field in self.LOG_DESC_FIELDS:
            val = getattr(instance, field, None)
            if val:
                parts.append(str(val))
        return ' - '.join(parts) if parts else str(instance)

    def _snapshot(self, instance):
        """生成实例快照

        外键取业务值（如 project_id）而不是本地自增 id，日志里才能看出
        「从哪个小区改到了哪个小区」。自动维护的时间戳不参与比对。
        """
        clean = {}
        text_fields = getattr(self, 'SNAPSHOT_TEXT_FIELDS', {})
        for field in instance._meta.concrete_fields:
            if getattr(field, 'auto_now', False) or getattr(field, 'auto_now_add', False):
                continue
            attr = field.attname if field.is_relation else field.name
            if field.attname in text_fields:
                # 外键默认记 id，日志里看不出含义；按约定改记名称
                related = getattr(instance, text_fields[field.attname], None)
                clean[field.attname] = str(related) if related is not None else None
                continue
            value = getattr(instance, attr, None)
            if isinstance(value, (list, dict)):
                clean[field.attname] = str(value)
            else:
                clean[field.attname] = value
        return clean

    # ---- 日志写入辅助（子类复用，避免各处重复实现）----
    def _log_create(self, instance):
        try:
            OperationLog.log(
                self.request, 'create', self.LOG_TABLE_NAME,
                instance.id, self._get_desc(instance),
            )
        except Exception:
            logger.warning('操作日志写入失败（create）', exc_info=True)

    def _log_update(self, instance, old_snapshot):
        new_snapshot = self._snapshot(instance)
        changes = None
        if old_snapshot:
            diffs = {}
            for k, v in new_snapshot.items():
                if old_snapshot.get(k) != v:
                    diffs[k] = {'old': old_snapshot.get(k), 'new': v}
            if diffs:
                changes = diffs
        try:
            OperationLog.log(
                self.request, 'update', self.LOG_TABLE_NAME,
                instance.id, self._get_desc(instance), changes,
            )
        except Exception:
            logger.warning('操作日志写入失败（update）', exc_info=True)

    def _log_delete(self, record_id, desc, old_snapshot):
        try:
            OperationLog.log(
                self.request, 'delete', self.LOG_TABLE_NAME,
                record_id, desc, {'before': old_snapshot},
            )
        except Exception:
            logger.warning('操作日志写入失败（delete）', exc_info=True)

    def perform_create(self, serializer):
        instance = serializer.save()
        self._log_create(instance)

    def perform_update(self, serializer):
        old_snapshot = self._snapshot(serializer.instance) if serializer.instance else None
        instance = serializer.save()
        self._log_update(instance, old_snapshot)

    def perform_destroy(self, instance):
        # 先删后记：删除失败（锁等待、连接中断）时不能留下「已删除」的假日志，
        # 与项目视图保持同一口径
        record_id = instance.id
        desc = self._get_desc(instance)
        old_snapshot = self._snapshot(instance)
        instance.delete()
        self._log_delete(record_id, desc, old_snapshot)


class FileUploadDownloadMixin:
    """文件上传/下载通用 Mixin，供项目文件、杂项备查等 ViewSet 复用"""

    MAX_FILE_SIZE = 66 * 1024 * 1024  # 66MB
    FILE_SUB_DIR = ''  # 子类覆盖：相对 MEDIA_ROOT 的存储子目录

    # 删除记录时是否连磁盘文件一起删。合同批量新增会让多条记录共用同一份
    # 文件，必须由合同自己判断「没有别的记录还在用」才删，因此置 False。
    DELETE_FILE_ON_DESTROY = True

    @staticmethod
    def _resolve_media_path(rel_path):
        """把库里的相对路径解析成绝对路径，并确保没有跑出 MEDIA_ROOT

        file_path 虽然只有上传接口能写，但直接改库仍可塞进
        ``../../etc/passwd``，下载接口会照着读。这里做一次兜底，
        越界一律当作文件不存在。
        """
        media_root = os.path.realpath(settings.MEDIA_ROOT)
        abs_path = os.path.realpath(os.path.join(media_root, rel_path or ''))
        try:
            inside = os.path.commonpath([media_root, abs_path]) == media_root
        except ValueError:
            # Windows 跨盘符时 commonpath 会抛 ValueError
            inside = False
        if not inside or abs_path == media_root:
            raise Http404('文件不存在')
        return abs_path

    def perform_destroy(self, instance):
        """删除记录时同步清理磁盘文件，避免 media 目录堆积孤儿文件

        审计 mixin 的 perform_destroy 在 MRO 里排在后面，先让它落日志并
        删库，再删文件；文件删失败只留个孤儿文件，不影响数据一致性。
        """
        super().perform_destroy(instance)
        if self.DELETE_FILE_ON_DESTROY:
            self._delete_stored_file(instance)

    def _file_referenced_by_others(self, obj, path):
        """同一张表里是否还有其他记录引用该路径

        合同批量新增会让多条记录共用同一份文件（file_path 相同）。
        替换或移除其中一条的附件时不能顺手删掉磁盘文件，否则其余
        记录的附件会静默丢失、下载 404——删除记录的路径已有引用
        检查（合同在 perform_destroy 里），这里补齐另外两条写路径。
        """
        if not path:
            return False
        model = type(obj)
        return model.objects.filter(file_path=path).exclude(pk=obj.pk).exists()

    def _delete_stored_file(self, obj):
        """删除记录时同步清理磁盘文件，避免 media 目录堆积孤儿文件"""
        path = getattr(obj, 'file_path', None)
        if not path:
            return
        try:
            abs_path = self._resolve_media_path(path)
        except Http404:
            return
        try:
            if os.path.exists(abs_path):
                os.remove(abs_path)
        except OSError:
            pass

    @action(detail=True, methods=['post'], url_path='upload-file',
            parser_classes=[MultiPartParser, FormParser])
    def upload_file(self, request, pk=None):
        """上传/替换文件"""
        obj = self.get_object()
        file = request.FILES.get('file')
        if not file:
            return Response({'error': '请选择文件'}, status=status.HTTP_400_BAD_REQUEST)

        if file.size > self.MAX_FILE_SIZE:
            return Response(
                {'error': f'文件大小不能超过 66MB（当前 {file.size / 1024 / 1024:.1f}MB）'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ext, allowed = _check_upload_ext(file.name)
        if not allowed:
            return Response(
                {'error': f'不支持的文件类型 {ext or "（无扩展名）"}，请上传文档、图片或压缩包'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 生成 UUID 存储文件名，保留原始扩展名
        stored_name = f'{uuid.uuid4().hex}{ext}'

        # 目录: project_docs/ 或 misc/
        # 路径一律用 POSIX 分隔符存库：Windows 开发时 os.path.join 会产生
        # 反斜杠，部署到 Linux 后同一个路径就找不到文件了。
        rel_dir = self.FILE_SUB_DIR
        abs_dir = os.path.join(settings.MEDIA_ROOT, rel_dir)
        os.makedirs(abs_dir, exist_ok=True)

        rel_path = posixpath.join(rel_dir, stored_name)
        abs_path = os.path.join(settings.MEDIA_ROOT, rel_path)

        # 先把新文件落盘
        with open(abs_path, 'wb') as f:
            for chunk in file.chunks():
                f.write(chunk)

        # 记下旧文件，等记录保存成功后再删。顺序反了的话，save 一旦失败
        # （比如文件名超长被数据库拒绝），旧附件已经没了，记录却还指着它。
        # 批量新增的合同共用一份文件：旧路径还有别的记录引用时不能删。
        old_path = obj.file_path
        shared = self._file_referenced_by_others(obj, old_path)
        old_abs = None
        if old_path and not shared:
            try:
                candidate = self._resolve_media_path(old_path)
            except Http404:
                candidate = None
            if candidate and candidate != os.path.realpath(abs_path):
                old_abs = candidate

        # 更新记录；file_name 按字段长度截断，超长会让 save 直接失败
        obj.file_name = file.name[:255]
        obj.file_path = rel_path
        obj.file_size = file.size
        obj.file_uploaded_at = timezone.now()
        obj.save(update_fields=[
            'file_name', 'file_path', 'file_size', 'file_uploaded_at', 'updated_at',
        ])

        if old_abs and os.path.exists(old_abs):
            try:
                os.remove(old_abs)
            except OSError:
                pass

        # 记录文件上传日志
        try:
            table = getattr(self, 'LOG_TABLE_NAME', '')
            desc = getattr(self, '_get_desc', lambda x: str(x))(obj)
            OperationLog.log(
                self.request, 'upload', table,
                obj.id, desc,
                {'file_name': file.name, 'file_size': file.size},
            )
        except Exception:
            logger.warning('操作日志写入失败（upload）', exc_info=True)

        return Response({
            'message': '文件上传成功',
            'file_name': obj.file_name,
            'file_size': obj.file_size,
            'file_uploaded_at': obj.file_uploaded_at,
        })

    @action(detail=True, methods=['get'], url_path='download-file')
    def download_file(self, request, pk=None):
        """下载文件"""
        obj = self.get_object()
        if not obj.file_path:
            return Response({'error': '该记录未上传文件'},
                            status=status.HTTP_404_NOT_FOUND)

        abs_path = self._resolve_media_path(obj.file_path)
        if not os.path.exists(abs_path):
            raise Http404('文件不存在')

        # 记录文件下载日志
        try:
            table = getattr(self, 'LOG_TABLE_NAME', '')
            desc = getattr(self, '_get_desc', lambda x: str(x))(obj)
            OperationLog.log(
                self.request, 'download', table,
                obj.id, desc, {'file_name': obj.file_name},
            )
        except Exception:
            logger.warning('操作日志写入失败（download）', exc_info=True)

        filename = obj.file_name or '文件'
        encoded = quote(filename)
        content_disposition = f"attachment; filename*=UTF-8''{encoded}"

        response = FileResponse(
            open(abs_path, 'rb'),
            content_type='application/octet-stream',
        )
        response['Content-Disposition'] = content_disposition
        response['Content-Length'] = str(os.path.getsize(abs_path))
        return response

    @action(detail=True, methods=['post'], url_path='remove-file')
    def remove_file(self, request, pk=None):
        """移除已上传的文件（删除磁盘文件并清空字段）"""
        obj = self.get_object()
        old_name = obj.file_name

        # 删除磁盘文件；被其他记录（批量新增的合同）共享时只清字段
        if obj.file_path and not self._file_referenced_by_others(obj, obj.file_path):
            try:
                abs_path = self._resolve_media_path(obj.file_path)
            except Http404:
                abs_path = None
            if abs_path and os.path.exists(abs_path):
                try:
                    os.remove(abs_path)
                except OSError:
                    pass

        # 清空文件字段
        obj.file_name = ''
        obj.file_path = ''
        obj.file_size = None
        obj.file_uploaded_at = None
        obj.save(update_fields=[
            'file_name', 'file_path', 'file_size', 'file_uploaded_at', 'updated_at',
        ])

        # 记录操作日志
        try:
            table = getattr(self, 'LOG_TABLE_NAME', '')
            desc = getattr(self, '_get_desc', lambda x: str(x))(obj)
            OperationLog.log(
                self.request, 'remove_file', table,
                obj.id, desc, {'file_name': old_name},
            )
        except Exception:
            logger.warning('操作日志写入失败（remove_file）', exc_info=True)

        return Response({'message': '文件已移除'})


__all__ = [
    'ALLOWED_UPLOAD_EXTENSIONS',
    'AmountSummaryMixin',
    'BikeContract',
    'BikeProjectFile',
    'BikeContractSerializer',
    'BikeProject',
    'BikeProjectFileSerializer',
    'BikeProjectInvestment',
    'BikeProjectInvestmentSerializer',
    'BikeProjectSerializer',
    'BikeSettlement',
    'BikeSettlementSerializer',
    'BusinessPartner',
    'BusinessPartnerSerializer',
    'CarContract',
    'CarProjectFile',
    'CarContractSerializer',
    'CarProject',
    'CarProjectFileSerializer',
    'CarProjectInvestment',
    'CarProjectInvestmentSerializer',
    'CarProjectSerializer',
    'CarSettlement',
    'CarSettlementSerializer',
    'ContractBatchCreateSerializer',
    'ContractBatchUpdateSerializer',
    'Count',
    'DjangoFilterBackend',
    'ExcelExportMixin',
    'FileResponse',
    'FileUploadDownloadMixin',
    'FormParser',
    'HasModelPermission',
    'Http404',
    'HttpResponse',
    'IsAuthenticated',
    'MiscRecord',
    'MiscRecordSerializer',
    'MultiPartParser',
    'OpenApiTypes',
    'OperationLog',
    'OperationLogMixin',
    'OperationLogSerializer',
    'OrderingFilter',
    'Q',
    'Response',
    'ScopedQuerysetMixin',
    'SearchFilter',
    'Sum',
    '_check_upload_ext',
    'action',
    'cache',
    'extend_schema',
    'json',
    'os',
    'quote',
    'settings',
    'status',
    'timezone',
    'transaction',
    'user_has_perm',
    'uuid',
    'viewsets',
]
