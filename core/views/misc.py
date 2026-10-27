"""杂项备查视图 — 公司级资料台账，不关联项目

因此没有项目存在性校验，也没有 own/dept 数据范围（由 rbac 只开放 none/all）。
"""

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated

from ..models import MiscRecord
from ..permissions import HasModelPermission
from ..platform.audit import OperationLogMixin
from ..platform.excel import ExcelExportMixin
from ..platform.files import FileUploadDownloadMixin
from ..platform.scoping import ScopedQuerysetMixin
from ..serializers import MiscRecordSerializer


class MiscRecordViewSet(FileUploadDownloadMixin, ExcelExportMixin, OperationLogMixin,
                        ScopedQuerysetMixin, viewsets.ModelViewSet):
    """杂项备查 API"""

    permission_classes = [IsAuthenticated, HasModelPermission]
    queryset = MiscRecord.objects.select_related('record_type', 'created_by')
    serializer_class = MiscRecordSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['record_type']
    search_fields = ['title', 'record_no', 'party_a', 'party_b', 'remark']
    ordering_fields = ['sign_date', 'valid_until', 'created_at']

    LOG_TABLE_NAME = 'misc_records'
    PERM_MODULE = 'misc'
    LOG_DESC_FIELDS = ['title', 'record_no']
    SNAPSHOT_TEXT_FIELDS = {'record_type_id': 'record_type'}
    FILE_SUB_DIR = 'misc'

    EXPORT_COLUMNS = [
        ('title', '标题'),
        ('record_type_name', '类型'),
        ('record_no', '编号'),
        ('party_a', '甲方'),
        ('party_b', '乙方'),
        ('party_c', '丙方'),
        ('sign_date', '签署日期'),
        ('valid_until', '有效期至'),
        ('file_name', '电子文件名'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '杂项备查导出'

    def perform_create(self, serializer):
        instance = serializer.save(created_by=self.request.user)
        self._log_create(instance)

    def perform_update(self, serializer):
        old_snapshot = self._snapshot(serializer.instance) if serializer.instance else None
        instance = serializer.save()
        self._log_update(instance, old_snapshot)
