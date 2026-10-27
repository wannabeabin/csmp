"""项目（小区）视图"""

from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..models import BikeProject, CarProject
from ..permissions import HasModelPermission
from ..platform.audit import OperationLogMixin
from ..platform.excel import ExcelExportMixin
from ..platform.scoping import ScopedQuerysetMixin
from ..serializers import BikeProjectSerializer, CarProjectSerializer


class BaseProjectViewSet(ExcelExportMixin, OperationLogMixin, ScopedQuerysetMixin, viewsets.ModelViewSet):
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

    def destroy(self, request, *args, **kwargs):
        """删除前检查业务引用

        db_constraint=False 的外键不会在数据库层拦住删除，必须显式检查。
        检查放在 destroy 而不是 perform_destroy：后者在审计 mixin 之后执行，
        会先写一条「已删除」日志再失败，日志就与实际状态不符了。
        """
        instance = self.get_object()
        self._assert_no_references(instance)
        return super().destroy(request, *args, **kwargs)

    def _assert_no_references(self, instance):
        from rest_framework.exceptions import ValidationError

        from ..models import (
            BikeContract,
            BikeProject,
            BikeProjectFile,
            BikeProjectInvestment,
            BikeSettlement,
            CarContract,
            CarProjectFile,
            CarProjectInvestment,
            CarSettlement,
        )

        if not instance.project_id:
            return
        if isinstance(instance, BikeProject):
            refs = (
                BikeContract, BikeSettlement, BikeProjectInvestment, BikeProjectFile,
            )
        else:
            refs = (
                CarContract, CarSettlement, CarProjectInvestment, CarProjectFile,
            )

        counts = [m.objects.filter(project_id=instance.project_id).count() for m in refs]
        if any(counts):
            raise ValidationError({
                'error': (
                    f'该项目已被 {counts[0]} 条合同、{counts[1]} 条结算、'
                    f'{counts[2]} 条投入、{counts[3]} 条文件记录引用，不能删除'
                )
            })

    def perform_destroy(self, instance):
        """先删数据再写日志

        顺序与默认 mixin 相反：一旦删除被外键保护拦下（并发写入的兜底路径），
        日志里不会留下一条「已删除」的假记录。
        """
        record_id = instance.id
        desc = self._get_desc(instance)
        snapshot = self._snapshot(instance)
        try:
            instance.delete()
        except Exception as exc:
            from rest_framework.exceptions import ValidationError
            from django.db.models.deletion import ProtectedError
            if isinstance(exc, ProtectedError):
                raise ValidationError({
                    'error': '该项目已被合同、结算、投入或文件记录引用，不能删除',
                })
            raise
        self._log_delete(record_id, desc, snapshot)

    @action(detail=False, methods=['get'], url_path='options')
    def project_options(self, request):
        """轻量下拉选项：只返回 id、名称与地区，供合同/结算/投入表单选择

        方法名不能叫 options —— 那会覆盖 DRF 的 APIView.options，
        使 HTTP OPTIONS 请求返回项目列表而不是接口元数据。
        """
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
