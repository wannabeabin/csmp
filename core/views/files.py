"""项目文件视图 — 汽车、单车各一张表，逻辑完全一致

一条记录 = 某个小区的一份文件，项目外键必填。附件走 FileUploadDownloadMixin
的统一处理：66MB 上限、扩展名白名单、UUID 命名、先写新文件再删旧文件。
"""

from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated

from ..models import BikeProjectFile, CarProjectFile
from ..permissions import HasModelPermission
from ..platform.audit import OperationLogMixin
from ..platform.excel import ExcelExportMixin
from ..platform.files import FileUploadDownloadMixin
from ..platform.scoping import ScopedQuerysetMixin
from ..serializers import BikeProjectFileSerializer, CarProjectFileSerializer


class BaseProjectFileViewSet(FileUploadDownloadMixin, ExcelExportMixin, OperationLogMixin,
                             ScopedQuerysetMixin, viewsets.ModelViewSet):
    """项目文件通用 ViewSet"""

    permission_classes = [IsAuthenticated, HasModelPermission]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['file_type', 'project']
    search_fields = [
        'title', 'file_no', 'party_a', 'party_b', 'party_c',
        'project__project_name', 'project__project_id',
    ]
    ordering_fields = ['file_date', 'valid_until', 'created_at']
    # 日志描述：文件名称 + 小区名，人工查日志时能直接认出来
    LOG_DESC_FIELDS = ['title', 'project_name']
    # 日志快照默认记外键 id，文件性质记名称才看得懂
    SNAPSHOT_TEXT_FIELDS = {'file_type_id': 'file_type'}

    EXPORT_COLUMNS = [
        ('project_name', '小区名称'),
        ('project_id', '小区ID'),
        ('title', '文件名称'),
        ('file_type_name', '文件性质'),
        ('file_no', '文件编号'),
        ('party_a', '甲方'),
        ('party_b', '乙方'),
        ('party_c', '丙方'),
        ('file_date', '签署/出具日期'),
        ('valid_until', '有效期至'),
        ('file_name', '电子文件名'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '项目文件导出'

    def perform_create(self, serializer):
        instance = serializer.save(created_by=self.request.user)
        self._log_create(instance)

    def perform_update(self, serializer):
        old_snapshot = self._snapshot(serializer.instance) if serializer.instance else None
        instance = serializer.save()
        self._log_update(instance, old_snapshot)


@extend_schema(tags=['项目文件'])
class CarProjectFileViewSet(BaseProjectFileViewSet):
    """汽车项目文件 API"""
    queryset = CarProjectFile.objects.select_related('project', 'file_type', 'created_by')
    serializer_class = CarProjectFileSerializer
    LOG_TABLE_NAME = 'car_project_files'
    PERM_MODULE = 'car_project_files'
    FILE_SUB_DIR = 'project-files/car'


@extend_schema(tags=['项目文件'])
class BikeProjectFileViewSet(BaseProjectFileViewSet):
    """单车项目文件 API"""
    queryset = BikeProjectFile.objects.select_related('project', 'file_type', 'created_by')
    serializer_class = BikeProjectFileSerializer
    LOG_TABLE_NAME = 'bike_project_files'
    PERM_MODULE = 'bike_project_files'
    FILE_SUB_DIR = 'project-files/bike'
