from django.core.cache import cache
from django.db import transaction
from django.db.models import Sum, Count, Q
from django.utils import timezone
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.parsers import MultiPartParser, FormParser
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from django.http import HttpResponse, FileResponse, Http404
from django.conf import settings
from urllib.parse import quote
import json
import os
import uuid

from .models import (
    CarProject,
    BikeProject,
    CarContract,
    BikeContract,
    CarSettlement,
    BikeSettlement,
    CarProjectInvestment,
    BikeProjectInvestment,
    ProjectDocumentMain,
    ProjectDocumentLink,
    MiscellaneousRecord,
    BusinessPartner,
    OperationLog,
)
from .serializers import (
    CarProjectSerializer,
    BikeProjectSerializer,
    CarContractSerializer,
    BikeContractSerializer,
    CarSettlementSerializer,
    BikeSettlementSerializer,
    CarProjectInvestmentSerializer,
    BikeProjectInvestmentSerializer,
    ProjectDocumentMainSerializer,
    MiscellaneousRecordSerializer,
    ContractBatchCreateSerializer,
    ContractBatchUpdateSerializer,
    BusinessPartnerSerializer,
    OperationLogSerializer,
)
from .permissions import HasModelPermission, user_has_perm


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


class OperationLogMixin:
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
        """生成实例的 JSON 快照"""
        from django.forms.models import model_to_dict
        d = model_to_dict(instance)
        # 过滤不可序列化的字段
        clean = {}
        for k, v in d.items():
            if isinstance(v, (list, dict)):
                clean[k] = str(v)
            elif hasattr(v, '__str__') and not isinstance(v, (int, float, bool, type(None))):
                clean[k] = str(v)
            else:
                clean[k] = v
        return clean

    # ---- 日志写入辅助（子类复用，避免各处重复实现）----
    def _log_create(self, instance):
        try:
            OperationLog.log(
                self.request, 'create', self.LOG_TABLE_NAME,
                instance.id, self._get_desc(instance),
            )
        except Exception:
            pass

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
            pass

    def _log_delete(self, record_id, desc, old_snapshot):
        try:
            OperationLog.log(
                self.request, 'delete', self.LOG_TABLE_NAME,
                record_id, desc, {'before': old_snapshot},
            )
        except Exception:
            pass

    def perform_create(self, serializer):
        instance = serializer.save()
        self._log_create(instance)

    def perform_update(self, serializer):
        old_snapshot = self._snapshot(serializer.instance) if serializer.instance else None
        instance = serializer.save()
        self._log_update(instance, old_snapshot)

    def perform_destroy(self, instance):
        record_id = instance.id
        desc = self._get_desc(instance)
        old_snapshot = self._snapshot(instance)
        self._log_delete(record_id, desc, old_snapshot)
        instance.delete()

    @action(detail=False, methods=['get'], url_path='export-excel')
    def export_excel(self, request):
        """导出当前查询结果为 Excel — 使用与 list 相同的过滤/搜索/排序逻辑"""
        import io
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from urllib.parse import quote

        # 检查导出权限
        if not user_has_perm(request.user, 'can_export'):
            return Response({'error': '没有导出权限'}, status=status.HTTP_403_FORBIDDEN)

        # 获取过滤后的查询集（与 list 使用相同的过滤逻辑）
        queryset = self.filter_queryset(self.get_queryset())

        # 序列化数据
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
                row.append(str(val))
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

        today = timezone.now().strftime('%Y%m%d')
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

class BaseProjectViewSet(OperationLogMixin, viewsets.ModelViewSet):
    """项目主数据通用 ViewSet

    合同、结算、投入均以 project_id 关联本表，删除前需确认无业务引用。
    """

    permission_classes = [IsAuthenticated, HasModelPermission]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['status', 'city', 'cooperation_mode', 'is_active']
    search_fields = ['project_id', 'project_name', 'address', 'platform_tag']
    ordering_fields = ['built_at', 'end_at', 'created_at', 'project_name']
    LOG_DESC_FIELDS = ['project_id', 'project_name']

    EXPORT_COLUMNS = [
        ('project_id', '小区ID'),
        ('project_name', '小区名称'),
        ('platform_tag', '标识'),
        ('cooperation_mode', '合作模式'),
        ('province', '省份'),
        ('city', '城市'),
        ('district', '区县'),
        ('address', '详细地址'),
        ('status', '状态'),
        ('built_at', '建站时间'),
        ('end_at', '撤场时间'),
        ('is_active', '启用'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '项目导出'

    def perform_destroy(self, instance):
        """被合同/结算/投入引用时拒绝删除，避免业务数据悬空"""
        from django.db.models.deletion import ProtectedError
        from rest_framework.exceptions import ValidationError
        try:
            super().perform_destroy(instance)
        except ProtectedError:
            raise ValidationError({'error': '该项目已被合同、结算或投入记录引用，不能删除'})

    @action(detail=False, methods=['get'], url_path='options')
    def options(self, request):
        """轻量下拉选项：只返回 id、名称与地区，供合同/结算/投入表单选择"""
        queryset = self.get_queryset().filter(is_active=True).values(
            'project_id', 'project_name', 'province', 'city', 'district', 'address', 'status',
        )
        keyword = request.query_params.get('search')
        if keyword:
            queryset = queryset.filter(project_name__icontains=keyword)
        return Response(list(queryset[:500]))


class CarProjectViewSet(BaseProjectViewSet):
    """汽车项目 API"""
    queryset = CarProject.objects.all()
    serializer_class = CarProjectSerializer
    LOG_TABLE_NAME = 'car_projects'
    VIEW_PERM = 'can_view_car_projects'
    EDIT_PERM = 'can_edit_car_projects'


class BikeProjectViewSet(BaseProjectViewSet):
    """单车项目 API"""
    queryset = BikeProject.objects.all()
    serializer_class = BikeProjectSerializer
    LOG_TABLE_NAME = 'bike_projects'
    VIEW_PERM = 'can_view_bike_projects'
    EDIT_PERM = 'can_edit_bike_projects'


# ============================================================
# 合同 ViewSet 基类
# ============================================================



class BaseContractViewSet(OperationLogMixin, viewsets.ModelViewSet):
    """合同管理通用 ViewSet"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['status', 'contract_type', 'deposit_status', 'department', 'project']
    search_fields = ['contract_code', 'contract_name', 'project__project_name', 'project__project_id', 'party_b', 'salesman', 'project_owner', 'department']
    ordering_fields = ['sign_date', 'end_date', 'created_at', 'device_count']
    LOG_DESC_FIELDS = ['contract_code', 'project_name']

    EXPORT_COLUMNS = [
        ('contract_code', '合同编号'),
        ('project_name', '小区名称'),
        ('project_id', '小区ID'),
        ('province', '省份'),
        ('city', '城市'),
        ('party_a', '甲方'),
        ('party_b', '乙方'),
        ('party_c', '丙方'),
        ('contract_type', '合同类型'),
        ('status', '状态'),
        ('sign_date', '签订日期'),
        ('start_date', '开始日期'),
        ('end_date', '结束日期'),
        ('device_count', '设备数量'),
        ('share_mode', '分成模式'),
        ('share_ratio', '分成比例'),
        ('deposit_amount', '押金金额'),
        ('deposit_status', '押金状态'),
        ('department', '部门'),
        ('project_owner', '项目负责人'),
        ('salesman', '业务员'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '合同导出'

    MAX_FILE_SIZE = 66 * 1024 * 1024  # 66MB

    def _get_contract_type_dir(self):
        """返回车型子目录名: car / bike"""
        qs = self.get_queryset()
        model = qs.model
        if model.__name__ == 'CarContract':
            return 'car'
        return 'bike'

    @action(detail=True, methods=['post'], url_path='upload-file',
            parser_classes=[MultiPartParser, FormParser])
    def upload_file(self, request, pk=None):
        """上传/替换合同文件"""
        contract = self.get_object()
        file = request.FILES.get('file')
        if not file:
            return Response({'error': '请选择文件'}, status=status.HTTP_400_BAD_REQUEST)

        if file.size > self.MAX_FILE_SIZE:
            return Response(
                {'error': f'文件大小不能超过 66MB（当前 {file.size / 1024 / 1024:.1f}MB）'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 扩展名白名单，避免上传可执行脚本类文件
        ext, allowed = _check_upload_ext(file.name)
        if not allowed:
            return Response(
                {'error': f'不支持的文件类型 {ext or "（无扩展名）"}，请上传文档、图片或压缩包'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 生成 UUID 存储文件名，保留原始扩展名
        stored_name = f'{uuid.uuid4().hex}{ext}'

        # 目录: contracts/car/ 或 contracts/bike/
        type_dir = self._get_contract_type_dir()
        rel_dir = os.path.join('contracts', type_dir)
        abs_dir = os.path.join(settings.MEDIA_ROOT, rel_dir)
        os.makedirs(abs_dir, exist_ok=True)

        rel_path = os.path.join(rel_dir, stored_name)
        abs_path = os.path.join(settings.MEDIA_ROOT, rel_path)

        # 如果替换文件，删除旧文件
        if contract.contract_file_path:
            old_abs = os.path.join(settings.MEDIA_ROOT, contract.contract_file_path)
            if os.path.exists(old_abs):
                try:
                    os.remove(old_abs)
                except OSError:
                    pass

        # 保存新文件
        with open(abs_path, 'wb') as f:
            for chunk in file.chunks():
                f.write(chunk)

        # 更新合同记录
        contract.contract_file_name = file.name
        contract.contract_file_path = rel_path
        contract.contract_file_size = file.size
        contract.contract_file_uploaded_at = timezone.now()
        contract.save(update_fields=[
            'contract_file_name', 'contract_file_path',
            'contract_file_size', 'contract_file_uploaded_at', 'updated_at',
        ])

        return Response({
            'message': '文件上传成功',
            'contract_file_name': contract.contract_file_name,
            'contract_file_size': contract.contract_file_size,
            'contract_file_uploaded_at': contract.contract_file_uploaded_at,
        })

    @action(detail=True, methods=['get'], url_path='download-file')
    def download_file(self, request, pk=None):
        """下载合同文件"""
        contract = self.get_object()
        if not contract.contract_file_path:
            return Response({'error': '该合同未上传文件'},
                            status=status.HTTP_404_NOT_FOUND)

        abs_path = os.path.join(settings.MEDIA_ROOT, contract.contract_file_path)
        if not os.path.exists(abs_path):
            raise Http404('文件不存在')

        # RFC 5987 编码中文文件名
        filename = contract.contract_file_name or '合同文件'
        encoded = quote(filename)
        content_disposition = f"attachment; filename*=UTF-8''{encoded}"

        response = FileResponse(
            open(abs_path, 'rb'),
            content_type='application/octet-stream',
        )
        response['Content-Disposition'] = content_disposition
        response['Content-Length'] = str(contract.contract_file_size or os.path.getsize(abs_path))
        return response

    @staticmethod
    def _parse_project_ids(raw):
        """把 project_ids 统一解析为列表

        multipart 下前端用 JSON.stringify 提交，这里兼容 JSON 字符串、
        单值字符串、原生列表三种形态。
        """
        if raw is None:
            return []
        if isinstance(raw, str):
            text = raw.strip()
            if not text:
                return []
            if text.startswith('['):
                try:
                    parsed = json.loads(text)
                except (json.JSONDecodeError, TypeError):
                    parsed = None
                if isinstance(parsed, list):
                    return parsed
            return [text]
        if isinstance(raw, (list, tuple)):
            return list(raw)
        return [str(raw)]

    @staticmethod
    def _updatable_fields(model_class):
        """可经 update() 直接写入的字段名集合

        排除主键、不可编辑字段，以及 auto_now / auto_now_add 自动维护字段
        （后者 update() 不会自动赋值，必须显式处理）。
        """
        names = set()
        for field in model_class._meta.concrete_fields:
            if field.primary_key or not field.editable:
                continue
            if getattr(field, 'auto_now', False) or getattr(field, 'auto_now_add', False):
                continue
            names.add(field.name)
            # 外键同时允许用 attname（如 project_id）提交，与单条接口字段名保持一致
            if field.is_relation and field.many_to_one:
                names.add(field.attname)
        return names

    @action(detail=False, methods=['post'], url_path='batch-create',
            parser_classes=[MultiPartParser, FormParser])
    def batch_create(self, request):
        """
        批量新增合同 — 一份合同信息 + 多个项目
        自动生成多条记录，每条关联的项目不同，其他字段相同
        支持同时上传合同文件，所有记录共享同一份文件
        """
        # project_ids 在 multipart 下是 JSON 字符串，先统一还原为列表
        project_ids = self._parse_project_ids(request.data.get('project_ids'))
        if not project_ids:
            return Response({'error': '请至少选择一个项目'},
                            status=status.HTTP_400_BAD_REQUEST)

        model_class = self.get_queryset().model

        # 收集合同字段（排除文件与 project_ids），跳过空值
        raw_data = {}
        for k, v in request.data.items():
            if k == 'file':
                continue
            if v in ('', 'null', None):
                continue
            raw_data[k] = v
        raw_data['project_ids'] = project_ids

        # 交给序列化器统一校验，未知字段直接拒绝（避免静默丢弃）
        serializer = ContractBatchCreateSerializer(data=raw_data)
        unknown = sorted(set(raw_data) - set(serializer.fields))
        if unknown:
            return Response(
                {'error': f'不支持的字段：{"、".join(unknown)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer.is_valid(raise_exception=True)
        contract_data = dict(serializer.validated_data)
        # 去重，避免同一个项目被重复生成多条合同
        project_ids = list(dict.fromkeys(contract_data.pop('project_ids')))

        # 强制从项目表选择：任一小区ID未登记则整批拒绝
        project_model = model_class._meta.get_field('project').related_model
        existing_ids = set(
            project_model.objects.filter(project_id__in=project_ids)
            .values_list('project_id', flat=True)
        )
        missing = [pid for pid in project_ids if pid not in existing_ids]
        if missing:
            return Response(
                {'error': f'以下项目不存在，请先在项目表中创建：{"、".join(missing)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 处理文件上传（先落盘，事务失败时回收，避免留下孤儿文件）
        uploaded_file = request.FILES.get('file')
        file_info = {}
        abs_path = None
        if uploaded_file:
            if uploaded_file.size > self.MAX_FILE_SIZE:
                return Response(
                    {'error': f'文件大小不能超过 66MB（当前 {uploaded_file.size / 1024 / 1024:.1f}MB）'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            ext, allowed = _check_upload_ext(uploaded_file.name)
            if not allowed:
                return Response(
                    {'error': f'不支持的文件类型 {ext or "（无扩展名）"}，请上传文档、图片或压缩包'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            stored_name = f'{uuid.uuid4().hex}{ext}'
            rel_dir = os.path.join('contracts', self._get_contract_type_dir())
            abs_dir = os.path.join(settings.MEDIA_ROOT, rel_dir)
            os.makedirs(abs_dir, exist_ok=True)
            rel_path = os.path.join(rel_dir, stored_name)
            abs_path = os.path.join(settings.MEDIA_ROOT, rel_path)

            with open(abs_path, 'wb') as f:
                for chunk in uploaded_file.chunks():
                    f.write(chunk)

            file_info = {
                'contract_file_name': uploaded_file.name,
                'contract_file_path': rel_path,
                'contract_file_size': uploaded_file.size,
                'contract_file_uploaded_at': timezone.now(),
            }

        try:
            # 多条记录要么全部成功，要么全部回滚，避免留下半截数据
            with transaction.atomic():
                created = [
                    model_class.objects.create(
                        project_id=project_id, **contract_data, **file_info,
                    )
                    for project_id in project_ids
                ]
        except Exception as exc:
            if abs_path and os.path.exists(abs_path):
                try:
                    os.remove(abs_path)
                except OSError:
                    pass
            return Response(
                {'error': f'批量创建失败：{exc}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        # 事务提交后再补写操作日志，避免日志记录到已回滚的数据
        for obj in created:
            self._log_create(obj)

        return Response(
            {
                'message': f'成功创建 {len(created)} 条合同记录',
                'created_ids': [obj.id for obj in created],
                'count': len(created),
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=['put'], url_path='batch-update')
    def batch_update(self, request):
        """
        批量更新合同
        - update_all=true: 按 contract_code 更新所有相同编号的记录
        - update_all=false: 仅更新指定 id 的单条记录
        """
        serializer = ContractBatchUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        contract_code = serializer.validated_data['contract_code']
        update_all = serializer.validated_data['update_all']
        update_data = dict(serializer.validated_data['data'])
        record_id = serializer.validated_data.get('id')
        model_class = self.get_queryset().model

        if not update_data:
            return Response(
                {'error': '没有需要更新的字段'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 字段白名单：防止非法字段名直接触发 FieldError 500
        allowed = self._updatable_fields(model_class)
        invalid = sorted(set(update_data) - allowed)
        if invalid:
            return Response(
                {'error': f'不支持的字段：{"、".join(invalid)}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 逐字段走模型转换，把类型/格式错误转成 400 而不是落到数据库层
        attname_fields = {
            f.attname: f for f in model_class._meta.concrete_fields
            if f.is_relation and f.many_to_one
        }
        cleaned = {}
        field_errors = {}
        for name, value in update_data.items():
            try:
                # project_id 这类外键 attname 取不到 get_field，需要按外键字段转换
                field = attname_fields.get(name) or model_class._meta.get_field(name)
                cleaned[name] = field.to_python(value)
            except Exception as exc:
                field_errors[name] = str(exc)
        if field_errors:
            return Response(
                {'error': '字段值非法', 'detail': field_errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 批量改项目时校验目标项目存在，避免写入悬空的项目ID
        if 'project_id' in cleaned:
            project_model = model_class._meta.get_field('project').related_model
            if not project_model.objects.filter(project_id=cleaned['project_id']).exists():
                return Response(
                    {'error': f'项目「{cleaned["project_id"]}」不存在，请先在项目表中创建'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        queryset = model_class.objects.filter(contract_code=contract_code)
        if not update_all:
            if not record_id:
                return Response(
                    {'error': '单条更新时必须提供 id'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(id=record_id)

        targets = list(queryset)
        if not targets:
            return Response(
                {'error': '记录不存在'},
                status=status.HTTP_404_NOT_FOUND,
            )

        old_snapshots = {obj.id: self._snapshot(obj) for obj in targets}

        # auto_now 不会被 update() 触发，必须显式写入 updated_at
        with transaction.atomic():
            updated = queryset.update(**cleaned, updated_at=timezone.now())

        # update() 绕过实例，需重新取库后再补写操作日志
        for obj in targets:
            obj.refresh_from_db()
            self._log_update(obj, old_snapshots.get(obj.id))

        return Response({
            'message': f'已更新 {updated} 条合同记录（contract_code={contract_code}）',
            'updated_count': updated,
        })

    @action(detail=False, methods=['get'], url_path='by-code')
    def by_contract_code(self, request):
        """根据合同编号查询所有关联的小区记录"""
        contract_code = request.query_params.get('contract_code')
        if not contract_code:
            return Response(
                {'error': '请提供 contract_code 参数'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        queryset = self.get_queryset().filter(contract_code=contract_code)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


    def perform_destroy(self, instance):
        """删除合同时一并清理磁盘上的合同文件"""
        file_path = instance.contract_file_path
        super().perform_destroy(instance)
        if file_path:
            abs_path = os.path.join(settings.MEDIA_ROOT, file_path)
            try:
                if os.path.exists(abs_path):
                    os.remove(abs_path)
            except OSError:
                pass


class CarContractViewSet(BaseContractViewSet):
    """汽车合同 API"""
    queryset = CarContract.objects.select_related('project')
    serializer_class = CarContractSerializer
    LOG_TABLE_NAME = 'car_contracts'
    VIEW_PERM = 'can_view_car_contracts'
    EDIT_PERM = 'can_edit_car_contracts'


class BikeContractViewSet(BaseContractViewSet):
    """单车合同 API"""
    queryset = BikeContract.objects.select_related('project')
    serializer_class = BikeContractSerializer
    LOG_TABLE_NAME = 'bike_contracts'
    VIEW_PERM = 'can_view_bike_contracts'
    EDIT_PERM = 'can_edit_bike_contracts'


# ============================================================
# 通用文件上传/下载 Mixin
# ============================================================

class FileUploadDownloadMixin:
    """文件上传/下载通用 Mixin，供项目文件、杂项备查等 ViewSet 复用"""

    MAX_FILE_SIZE = 66 * 1024 * 1024  # 66MB
    FILE_SUB_DIR = ''  # 子类覆盖，如 'project_docs' / 'misc'

    def _delete_stored_file(self, obj):
        """删除记录时同步清理磁盘文件，避免 media 目录堆积孤儿文件"""
        path = getattr(obj, 'file_path', None)
        if not path:
            return
        abs_path = os.path.join(settings.MEDIA_ROOT, path)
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
        rel_dir = self.FILE_SUB_DIR
        abs_dir = os.path.join(settings.MEDIA_ROOT, rel_dir)
        os.makedirs(abs_dir, exist_ok=True)

        rel_path = os.path.join(rel_dir, stored_name)
        abs_path = os.path.join(settings.MEDIA_ROOT, rel_path)

        # 替换文件时删除旧文件
        if obj.file_path:
            old_abs = os.path.join(settings.MEDIA_ROOT, obj.file_path)
            if os.path.exists(old_abs):
                try:
                    os.remove(old_abs)
                except OSError:
                    pass

        # 保存新文件
        with open(abs_path, 'wb') as f:
            for chunk in file.chunks():
                f.write(chunk)

        # 更新记录
        obj.file_name = file.name
        obj.file_path = rel_path
        obj.file_size = file.size
        obj.file_uploaded_at = timezone.now()
        obj.save(update_fields=[
            'file_name', 'file_path', 'file_size', 'file_uploaded_at', 'updated_at',
        ])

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
            pass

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

        abs_path = os.path.join(settings.MEDIA_ROOT, obj.file_path)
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
            pass

        filename = obj.file_name or '文件'
        encoded = quote(filename)
        content_disposition = f"attachment; filename*=UTF-8''{encoded}"

        response = FileResponse(
            open(abs_path, 'rb'),
            content_type='application/octet-stream',
        )
        response['Content-Disposition'] = content_disposition
        response['Content-Length'] = str(obj.file_size or os.path.getsize(abs_path))
        return response

    @action(detail=True, methods=['post'], url_path='remove-file')
    def remove_file(self, request, pk=None):
        """移除已上传的文件（删除磁盘文件并清空字段）"""
        obj = self.get_object()
        old_name = obj.file_name

        # 删除磁盘文件
        if obj.file_path:
            abs_path = os.path.join(settings.MEDIA_ROOT, obj.file_path)
            if os.path.exists(abs_path):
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
            pass

        return Response({'message': '文件已移除'})


# ============================================================
# 结算 ViewSet 基类
# ============================================================

class BaseSettlementViewSet(OperationLogMixin, viewsets.ModelViewSet):
    """结算管理通用 ViewSet"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['fee_type', 'is_paid', 'contract_id', 'project']
    search_fields = ['project__project_name', 'project__project_id', 'remark']
    ordering_fields = ['period_start', 'period_end', 'amount', 'created_at']
    LOG_DESC_FIELDS = ['project_name', 'fee_type']

    EXPORT_COLUMNS = [
        ('project_name', '小区名称'),
        ('project_id', '小区ID'),
        ('contract_id', '关联合同ID'),
        ('period_start', '结算开始日期'),
        ('period_end', '结算结束日期'),
        ('fee_type', '费用类型'),
        ('amount', '金额'),
        ('payee_partner_name', '收款方'),
        ('payee_bank_name', '收款开户行'),
        ('payee_bank_account', '收款账号'),
        ('payer_partner_name', '支付方'),
        ('payment_method', '付款方式'),
        ('payment_reference', '付款流水号'),
        ('payer_account_tail', '付款账号末四位'),
        ('is_paid', '是否已付'),
        ('paid_date', '付款日期'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '结算导出'

    def perform_create(self, serializer):
        """创建时自动记录录入人 + 操作日志"""
        instance = serializer.save(created_by=self.request.user)
        self._log_create(instance)

    def perform_update(self, serializer):
        """更新时不修改录入人 + 记录操作日志"""
        old_snapshot = self._snapshot(serializer.instance) if serializer.instance else None
        instance = serializer.save()
        self._log_update(instance, old_snapshot)


class CarSettlementViewSet(BaseSettlementViewSet):
    """汽车结算 API"""
    queryset = CarSettlement.objects.select_related(
        'project', 'payee_partner', 'payer_partner', 'created_by',
    )
    serializer_class = CarSettlementSerializer
    LOG_TABLE_NAME = 'car_settlements'
    VIEW_PERM = 'can_view_car_settlements'
    EDIT_PERM = 'can_edit_car_settlements'


class BikeSettlementViewSet(BaseSettlementViewSet):
    """单车结算 API"""
    queryset = BikeSettlement.objects.select_related(
        'project', 'payee_partner', 'payer_partner', 'created_by',
    )
    serializer_class = BikeSettlementSerializer
    LOG_TABLE_NAME = 'bike_settlements'
    VIEW_PERM = 'can_view_bike_settlements'
    EDIT_PERM = 'can_edit_bike_settlements'


# ============================================================
# 项目投入 ViewSet 基类
# ============================================================

class BaseProjectInvestmentViewSet(OperationLogMixin, viewsets.ModelViewSet):
    """项目投入通用 ViewSet"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['investment_type', 'project']
    search_fields = ['project__project_name', 'project__project_id', 'remark', 'payment_reference']
    ordering_fields = ['investment_date', 'paid_date', 'amount', 'created_at']
    LOG_DESC_FIELDS = ['project_name', 'investment_type']

    EXPORT_COLUMNS = [
        ('project_name', '小区名称'),
        ('project_id', '小区ID'),
        ('investment_type', '投入类型'),
        ('amount', '金额'),
        ('investment_date', '投入发生日期'),
        ('paid_date', '付款日期'),
        ('payee_partner_name', '收款方'),
        ('payee_bank_name', '收款开户行'),
        ('payee_bank_account', '收款账号'),
        ('payer_partner_name', '支付方'),
        ('payment_method', '付款方式'),
        ('payment_reference', '付款流水号'),
        ('payer_account_tail', '付款账号末四位'),
        ('contract_id', '关联合同ID'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '项目投入导出'

    def perform_create(self, serializer):
        """创建时自动记录录入人 + 操作日志"""
        instance = serializer.save(created_by=self.request.user)
        self._log_create(instance)


class CarProjectInvestmentViewSet(BaseProjectInvestmentViewSet):
    """汽车项目投入 API"""
    queryset = CarProjectInvestment.objects.select_related(
        'project', 'payee_partner', 'payer_partner', 'created_by',
    )
    serializer_class = CarProjectInvestmentSerializer
    LOG_TABLE_NAME = 'car_project_investments'
    VIEW_PERM = 'can_view_investments'
    EDIT_PERM = 'can_edit_investments'


class BikeProjectInvestmentViewSet(BaseProjectInvestmentViewSet):
    """单车项目投入 API"""
    queryset = BikeProjectInvestment.objects.select_related(
        'project', 'payee_partner', 'payer_partner', 'created_by',
    )
    serializer_class = BikeProjectInvestmentSerializer
    LOG_TABLE_NAME = 'bike_project_investments'
    VIEW_PERM = 'can_view_investments'
    EDIT_PERM = 'can_edit_investments'


# ============================================================
# 项目文件 ViewSet
# ============================================================

class ProjectDocumentViewSet(OperationLogMixin, FileUploadDownloadMixin, viewsets.ModelViewSet):
    """项目关联文件 API"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    VIEW_PERM = 'can_view_documents'
    EDIT_PERM = 'can_edit_documents'
    queryset = ProjectDocumentMain.objects.prefetch_related('project_links')
    serializer_class = ProjectDocumentMainSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['document_type']
    search_fields = ['document_name', 'document_no', 'quick_code', 'issuing_authority']
    ordering_fields = ['sign_date', 'created_at']
    FILE_SUB_DIR = 'project_docs'
    LOG_TABLE_NAME = 'project_documents'
    LOG_DESC_FIELDS = ['document_name']

    EXPORT_COLUMNS = [
        ('document_name', '文件名称'),
        ('document_type', '文件性质'),
        ('document_no', '文件编号'),
        ('sign_date', '签署日期'),
        ('issuing_authority', '出具单位'),
        ('quick_code', '快速查询码'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '项目文件导出'

    # ---- 关联小区同步（一份文件可关联多个小区）----
    def _sync_project_links(self, instance, links):
        """同步「文件-项目」关联：先校验再重建，按（业务线, 小区ID）去重

        project_name 由项目表回填，避免文件里存的小区名与项目表长期不一致。
        """
        from rest_framework.exceptions import ValidationError as DRFValidationError

        rows = []
        seen = set()
        for item in links or []:
            business_line = (item.get('business_line') or '').strip()
            project_id = str(item.get('project_id') or '').strip()
            if not business_line or not project_id:
                continue
            key = (business_line, project_id)
            if key in seen:
                continue
            project_model = CarProject if business_line == 'car' else BikeProject
            project = project_model.objects.filter(project_id=project_id).first()
            if not project:
                raise DRFValidationError(
                    {'error': f'项目「{project_id}」不存在，请先在项目表中创建'}
                )
            seen.add(key)
            rows.append(ProjectDocumentLink(
                document=instance,
                business_line=business_line,
                project_id=project_id,
                project_name=project.project_name,
            ))

        ProjectDocumentLink.objects.filter(document=instance).delete()
        if rows:
            ProjectDocumentLink.objects.bulk_create(rows)

    def perform_create(self, serializer):
        # 关联小区是写入端字段，不能落到 ProjectDocumentMain 上，需先取出
        links = serializer.validated_data.pop('project_links_input', None)
        with transaction.atomic():
            instance = serializer.save()
            if links is not None:
                self._sync_project_links(instance, links)
        self._log_create(instance)

    def perform_update(self, serializer):
        links = serializer.validated_data.pop('project_links_input', None)
        old_snapshot = self._snapshot(serializer.instance) if serializer.instance else None
        with transaction.atomic():
            instance = serializer.save()
            # 仅当请求显式带了该字段才同步，避免局部更新误清空关联
            if links is not None:
                self._sync_project_links(instance, links)
        self._log_update(instance, old_snapshot)

    def perform_destroy(self, instance):
        self._delete_stored_file(instance)
        super().perform_destroy(instance)

    @action(detail=False, methods=['get'], url_path='by-project')
    def by_project(self, request):
        """查询某个小区关联的所有文件"""
        project_name = request.query_params.get('project_name')
        if not project_name:
            return Response(
                {'error': '请提供 project_name 参数'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        document_ids = ProjectDocumentLink.objects.filter(
            project_name=project_name
        ).values_list('document_id', flat=True)
        queryset = self.get_queryset().filter(id__in=document_ids)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


# ============================================================
# 杂项备查 ViewSet
# ============================================================

class MiscellaneousRecordViewSet(OperationLogMixin, FileUploadDownloadMixin, viewsets.ModelViewSet):
    """杂项备查 API"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    VIEW_PERM = 'can_view_misc'
    EDIT_PERM = 'can_edit_misc'
    queryset = MiscellaneousRecord.objects.all()
    serializer_class = MiscellaneousRecordSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['record_type']
    search_fields = ['title', 'record_no', 'quick_code', 'counterparty']
    ordering_fields = ['sign_date', 'created_at']
    FILE_SUB_DIR = 'misc'
    LOG_TABLE_NAME = 'miscellaneous_records'
    LOG_DESC_FIELDS = ['title']

    def perform_destroy(self, instance):
        self._delete_stored_file(instance)
        super().perform_destroy(instance)

    EXPORT_COLUMNS = [
        ('title', '标题'),
        ('record_type', '记录类型'),
        ('record_no', '编号'),
        ('sign_date', '日期'),
        ('counterparty', '对方单位'),
        ('quick_code', '快速查询码'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '杂项备查导出'


# ============================================================
# 往来单位
# ============================================================

class BusinessPartnerViewSet(OperationLogMixin, viewsets.ModelViewSet):
    """往来单位管理"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    VIEW_PERM = 'can_view_business_partners'
    EDIT_PERM = 'can_edit_business_partners'
    queryset = BusinessPartner.objects.all()
    serializer_class = BusinessPartnerSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['is_active']
    search_fields = ['name', 'short_name', 'credit_code']
    ordering_fields = ['name', 'created_at']
    ordering = ['name']
    LOG_TABLE_NAME = 'business_partners'
    LOG_DESC_FIELDS = ['name']

    EXPORT_COLUMNS = [
        ('name', '公司名称'),
        ('short_name', '简称'),
        ('account_label', '账户标签'),
        ('credit_code', '统一社会信用代码'),
        ('bank_name', '开户行'),
        ('bank_account', '账号'),
        ('address', '公司地址'),
        ('phone', '联系电话'),
        ('contact_person', '联系人'),
        ('is_active', '启用'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '往来单位导出'

    def get_permissions(self):
        """列表/详情/启用列表对登录用户开放（结算表单选往来单位需要）

        其余动作 —— 含导出与增删改 —— 统一走细粒度权限校验。
        原实现把 export-excel 一并归入 IsAdminUser（is_staff），
        导致拥有 can_export 的非 staff 用户点导出必然 403。
        """
        if self.action in ('list', 'retrieve', 'active'):
            return [IsAuthenticated()]
        return [IsAuthenticated(), HasModelPermission()]

    @action(detail=False, methods=['get'])
    def active(self, request):
        """获取启用的往来单位列表（下拉用）"""
        partners = BusinessPartner.objects.filter(is_active=True).order_by('name')
        serializer = self.get_serializer(partners, many=True)
        return Response(serializer.data)


# ============================================================
# 操作日志 API
# ============================================================

class OperationLogViewSet(viewsets.ReadOnlyModelViewSet):
    """操作日志 API（只读）"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    VIEW_PERM = 'can_view_logs'
    queryset = OperationLog.objects.all()
    serializer_class = OperationLogSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['action', 'table_name', 'user']
    search_fields = ['username', 'record_desc', 'ip_address']
    ordering_fields = ['created_at']
    ordering = ['-created_at']

    EXPORT_COLUMNS = [
        ('username', '操作人'),
        ('action_display', '操作类型'),
        ('table_name_display', '表名'),
        ('record_id', '记录ID'),
        ('record_desc', '记录描述'),
        ('ip_address', 'IP地址'),
        ('created_at', '操作时间'),
    ]
    EXPORT_FILENAME = '操作日志导出'

    @action(detail=False, methods=['get'], url_path='export-excel')
    def export_excel(self, request):
        """导出当前查询结果为 Excel"""
        import io
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from urllib.parse import quote

        if not user_has_perm(request.user, 'can_export'):
            return Response({'error': '没有导出权限'}, status=status.HTTP_403_FORBIDDEN)

        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        data = serializer.data

        wb = Workbook()
        ws = wb.active
        ws.title = '操作日志'

        headers = [col[1] for col in self.EXPORT_COLUMNS]
        ws.append(headers)

        for row_data in data:
            row = []
            for field_name, _ in self.EXPORT_COLUMNS:
                val = row_data.get(field_name, '')
                if val is None:
                    val = ''
                row.append(str(val))
            ws.append(row)

        header_font = Font(bold=True, color='FFFFFF')
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        for col in range(1, len(self.EXPORT_COLUMNS) + 1):
            cell = ws.cell(row=1, column=col)
            cell.font = header_font
            cell.fill = header_fill
            ws.column_dimensions[cell.column_letter].width = 18

        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        today = timezone.now().strftime('%Y%m%d')
        filename = f'{self.EXPORT_FILENAME}_{today}.xlsx'
        encoded = quote(filename)

        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f"attachment; filename*=UTF-8''{encoded}"
        return response

    @action(detail=False, methods=['get'], url_path='by-table')
    def by_table(self, request):
        """查询某张表某条记录的操作历史"""
        table_name = request.query_params.get('table_name')
        record_id = request.query_params.get('record_id')
        if not table_name or not record_id:
            return Response(
                {'error': '请提供 table_name 和 record_id 参数'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        queryset = self.get_queryset().filter(
            table_name=table_name,
            record_id=record_id,
        )
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


# ============================================================
# 首页看板 API
# ============================================================

class DashboardViewSet(viewsets.ViewSet):
    """首页看板统计数据"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    VIEW_PERM = 'can_view_dashboard'

    def list(self, request):
        """看板数据：聚合查询较重，缓存 60 秒；带 refresh=1 可强制刷新"""
        cache_key = 'dashboard:v1'
        if request.query_params.get('refresh') == '1':
            cache.delete(cache_key)

        payload = cache.get(cache_key)
        if payload is None:
            payload = self._build_payload()
            cache.set(cache_key, payload, 60)
        return Response(payload)

    def _build_payload(self):
        today = timezone.now().date()
        first_day_of_month = today.replace(day=1)

        # 本月已付（按付款日期）
        car_paid_this_month = CarSettlement.objects.filter(
            paid_date__gte=first_day_of_month,
            paid_date__lte=today,
            is_paid=True,
        ).aggregate(total=Sum('amount'))['total'] or 0
        bike_paid_this_month = BikeSettlement.objects.filter(
            paid_date__gte=first_day_of_month,
            paid_date__lte=today,
            is_paid=True,
        ).aggregate(total=Sum('amount'))['total'] or 0

        # —— 汽车合同统计 ——
        car_total = CarContract.objects.values('contract_code').distinct().count()
        car_active = CarContract.objects.filter(
            status='运营中'
        ).values('contract_code').distinct().count()
        car_devices = CarContract.objects.filter(
            status='运营中'
        ).aggregate(total=Sum('device_count'))['total'] or 0

        # —— 单车合同统计 ——
        bike_total = BikeContract.objects.values('contract_code').distinct().count()
        bike_active = BikeContract.objects.filter(
            status='运营中'
        ).values('contract_code').distinct().count()
        bike_devices = BikeContract.objects.filter(
            status='运营中'
        ).aggregate(total=Sum('device_count'))['total'] or 0

        # —— 汽车结算统计 ——
        car_agg = CarSettlement.objects.aggregate(
            total_amount=Sum('amount'),
            unpaid_amount=Sum('amount', filter=Q(is_paid=False)),
            paid_amount=Sum('amount', filter=Q(is_paid=True)),
        )
        car_settlements = {k: (v or 0) for k, v in car_agg.items()}

        # —— 单车结算统计 ——
        bike_agg = BikeSettlement.objects.aggregate(
            total_amount=Sum('amount'),
            unpaid_amount=Sum('amount', filter=Q(is_paid=False)),
            paid_amount=Sum('amount', filter=Q(is_paid=True)),
        )
        bike_settlements = {k: (v or 0) for k, v in bike_agg.items()}

        # —— 汽车费用类型分布 ——
        car_fee_breakdown = list(
            CarSettlement.objects.values('fee_type')
            .annotate(amount=Sum('amount'))
            .order_by('-amount')
        )

        # —— 单车费用类型分布 ——
        bike_fee_breakdown = list(
            BikeSettlement.objects.values('fee_type')
            .annotate(amount=Sum('amount'))
            .order_by('-amount')
        )

        # —— 汽车合同状态分布 ——
        car_status_breakdown = list(
            CarContract.objects.values('status')
            .annotate(count=Count('id'))
            .order_by('-count')
        )

        # —— 单车合同状态分布 ——
        bike_status_breakdown = list(
            BikeContract.objects.values('status')
            .annotate(count=Count('id'))
            .order_by('-count')
        )

        return {
            'overview': {
                'car': {
                    'total_contracts': car_total,
                    'active_contracts': car_active,
                    'total_devices': car_devices,
                },
                'bike': {
                    'total_contracts': bike_total,
                    'active_contracts': bike_active,
                    'total_devices': bike_devices,
                },
                'combined': {
                    'total_contracts': car_total + bike_total,
                    'active_contracts': car_active + bike_active,
                    'total_devices': car_devices + bike_devices,
                },
            },
            'settlements': {
                'car': {
                    'total_amount': car_settlements['total_amount'] or 0,
                    'paid_amount': car_settlements['paid_amount'] or 0,
                    'unpaid_amount': car_settlements['unpaid_amount'] or 0,
                    'paid_this_month': car_paid_this_month,
                },
                'bike': {
                    'total_amount': bike_settlements['total_amount'] or 0,
                    'paid_amount': bike_settlements['paid_amount'] or 0,
                    'unpaid_amount': bike_settlements['unpaid_amount'] or 0,
                    'paid_this_month': bike_paid_this_month,
                },
                'combined': {
                    'total_amount': (car_settlements['total_amount'] or 0) + (bike_settlements['total_amount'] or 0),
                    'paid_amount': (car_settlements['paid_amount'] or 0) + (bike_settlements['paid_amount'] or 0),
                    'unpaid_amount': (car_settlements['unpaid_amount'] or 0) + (bike_settlements['unpaid_amount'] or 0),
                    'paid_this_month': car_paid_this_month + bike_paid_this_month,
                },
            },
            'fee_breakdown': {
                'car': car_fee_breakdown,
                'bike': bike_fee_breakdown,
            },
            'status_breakdown': {
                'car': car_status_breakdown,
                'bike': bike_status_breakdown,
            },
        }
