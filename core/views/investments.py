"""项目投入视图"""

import django_filters
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated

from ..models import BikeProjectInvestment, CarProjectInvestment
from ..permissions import HasModelPermission
from ..platform.audit import OperationLogMixin
from ..exports.mixin import ExcelExportMixin
from ..platform.aggregate import AmountSummaryMixin
from ..platform.scoping import ScopedQuerysetMixin
from ..serializers import (
    BikeProjectInvestmentSerializer,
    CarProjectInvestmentSerializer,
)


# ============================================================
# 项目投入 ViewSet 基类
# ============================================================

class CarInvestmentFilter(django_filters.FilterSet):
    """投入筛选：日期区间用 paid_date__gte / __lte

    投入表只保留付款日期（回本起点取项目建站时间），日期筛选按它来。
    """

    class Meta:
        model = CarProjectInvestment
        fields = {
            'investment_type': ['exact'],
            'project': ['exact'],
            'paid_date': ['gte', 'lte'],
        }


class BikeInvestmentFilter(django_filters.FilterSet):
    class Meta:
        model = BikeProjectInvestment
        fields = {
            'investment_type': ['exact'],
            'project': ['exact'],
            'paid_date': ['gte', 'lte'],
        }


class BaseProjectInvestmentViewSet(ExcelExportMixin, AmountSummaryMixin, OperationLogMixin, ScopedQuerysetMixin, viewsets.ModelViewSet):
    """项目投入通用 ViewSet"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    search_fields = ['project__project_name', 'project__project_id', 'remark', 'payment_reference']
    ordering_fields = ['paid_date', 'amount', 'created_at']
    LOG_DESC_FIELDS = ['project_name', 'investment_type']
    # 日志快照默认记外键 id，投入类型记名称才看得懂
    SNAPSHOT_TEXT_FIELDS = {'investment_type_id': 'investment_type'}

    EXPORT_COLUMNS = [
        ('project_name', '小区名称'),
        ('project_id', '小区ID'),
        ('investment_type_name', '投入类型'),
        ('amount', '金额'),
        ('paid_date', '付款日期'),
        ('payee_name', '收款方名称'),
        ('payee_bank_name', '收款开户行'),
        ('payee_bank_account', '收款账号'),
        ('payer_name', '付款方名称'),
        ('payer_bank_name', '付款开户行'),
        ('payer_bank_account', '付款账号'),
        ('payment_method', '付款方式'),
        ('payment_reference', '付款流水号'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '项目投入导出'
    EXPORT_NUMERIC_FIELDS = ('amount',)

    def perform_create(self, serializer):
        """创建时自动记录录入人 + 操作日志"""
        instance = serializer.save(created_by=self.request.user)
        self._log_create(instance)


@extend_schema(tags=['投入'])
class CarProjectInvestmentViewSet(BaseProjectInvestmentViewSet):
    """汽车项目投入 API"""
    queryset = CarProjectInvestment.objects.select_related(
        'project', 'investment_type', 'created_by',
    )
    serializer_class = CarProjectInvestmentSerializer
    filterset_class = CarInvestmentFilter
    LOG_TABLE_NAME = 'car_project_investments'
    PERM_MODULE = 'car_investments'


@extend_schema(tags=['投入'])
class BikeProjectInvestmentViewSet(BaseProjectInvestmentViewSet):
    """单车项目投入 API"""
    queryset = BikeProjectInvestment.objects.select_related(
        'project', 'investment_type', 'created_by',
    )
    serializer_class = BikeProjectInvestmentSerializer
    filterset_class = BikeInvestmentFilter
    LOG_TABLE_NAME = 'bike_project_investments'
    PERM_MODULE = 'bike_investments'
