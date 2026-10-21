"""项目（小区）视图"""

from .common import (
    BikeProject,
    BikeProjectSerializer,
    CarProject,
    CarProjectSerializer,
    DjangoFilterBackend,
    HasModelPermission,
    IsAuthenticated,
    OperationLogMixin,
    OrderingFilter,
    Response,
    ScopedQuerysetMixin,
    SearchFilter,
    action,
    extend_schema,
    viewsets,
)


class BaseProjectViewSet(OperationLogMixin, ScopedQuerysetMixin, viewsets.ModelViewSet):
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
        ('owner_name', '项目负责人'),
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


@extend_schema(tags=['项目'])
class CarProjectViewSet(BaseProjectViewSet):
    """汽车项目 API"""
    queryset = CarProject.objects.select_related('owner', 'owner__profile')
    serializer_class = CarProjectSerializer
    LOG_TABLE_NAME = 'car_projects'
    PERM_MODULE = 'car_projects'


@extend_schema(tags=['项目'])
class BikeProjectViewSet(BaseProjectViewSet):
    """单车项目 API"""
    queryset = BikeProject.objects.select_related('owner', 'owner__profile')
    serializer_class = BikeProjectSerializer
    LOG_TABLE_NAME = 'bike_projects'
    PERM_MODULE = 'bike_projects'
