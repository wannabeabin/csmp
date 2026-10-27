"""附件上传、下载、移除的公共 Mixin。

负责扩展名白名单、66MB 上限、UUID 命名、路径穿越校验与共享引用检查；
不承担业务权限与列表导出。
"""

from __future__ import annotations

import logging
import os
import posixpath
import uuid
from urllib.parse import quote

from django.conf import settings
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from ..models import OperationLog

logger = logging.getLogger(__name__)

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


class FileUploadDownloadMixin:
    """文件上传/下载通用 Mixin，供项目文件、杂项备查、合同等 ViewSet 复用"""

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
