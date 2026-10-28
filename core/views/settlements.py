"""结算视图"""

import django_filters
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated

from ..models import BikeSettlement, CarSettlement
from ..permissions import HasModelPermission
from ..platform.audit import OperationLogMixin
from ..exports.mixin import ExcelExportMixin
from ..platform.aggregate import AmountSummaryMixin
from ..platform.scoping import ScopedQuerysetMixin
from ..serializers import BikeSettlementSerializer, CarSettlementSerializer


class BaseSettlementFilter(django_filters.FilterSet):
    """结算筛选：在原有字段之外补日期区间

    区间语义是「与所选周期有重叠」：结算结束 >= 起始 且 结算开始 <= 结束。
    跨月单据不会被漏掉，按单月筛选也能取到它。
    """

    period_start = django_filters.DateFilter(field_name='period_end', lookup_expr='gte')
    period_end = django_filters.DateFilter(field_name='period_start', lookup_expr='lte')


class CarSettlementFilter(BaseSettlementFilter):
    class Meta:
        model = CarSettlement
        fields = ['fee_type', 'is_paid', 'project']


class BikeSettlementFilter(BaseSettlementFilter):
    class Meta:
        model = BikeSettlement
        fields = ['fee_type', 'is_paid', 'project']


# ============================================================
# 结算 ViewSet 基类
# ============================================================

class BaseSettlementViewSet(ExcelExportMixin, AmountSummaryMixin, OperationLogMixin, ScopedQuerysetMixin, viewsets.ModelViewSet):
    """结算管理通用 ViewSet"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    search_fields = ['project__project_name', 'project__project_id', 'remark']
    ordering_fields = ['period_start', 'period_end', 'amount', 'created_at']
    LOG_DESC_FIELDS = ['project_name', 'fee_type']
    # 日志快照默认记录外键 id，费用类型记名称才看得懂
    SNAPSHOT_TEXT_FIELDS = {'fee_type_id': 'fee_type'}
    SUMMARY_PAID_FIELD = 'is_paid'

    EXPORT_COLUMNS = [
        ('project_name', '小区名称'),
        ('project_id', '小区ID'),
        ('period_start', '结算开始日期'),
        ('period_end', '结算结束日期'),
        ('fee_type_name', '费用类型'),
        ('amount', '金额'),
        ('payee_name', '收款方名称'),
        ('payee_bank_name', '收款开户行'),
        ('payee_bank_account', '收款账号'),
        ('payer_name', '付款方名称'),
        ('payer_bank_name', '付款开户行'),
        ('payer_bank_account', '付款账号'),
        ('payment_method', '付款方式'),
        ('payment_reference', '付款流水号'),
        ('is_paid', '是否已付'),
        ('paid_date', '付款日期'),
        ('remark', '备注'),
    ]
    EXPORT_FILENAME = '结算导出'
    EXPORT_NUMERIC_FIELDS = ('amount',)

    def perform_create(self, serializer):
        """创建时自动记录录入人 + 操作日志"""
        instance = serializer.save(created_by=self.request.user)
        self._log_create(instance)

    def perform_update(self, serializer):
        """更新时不修改录入人 + 记录操作日志"""
        old_snapshot = self._snapshot(serializer.instance) if serializer.instance else None
        instance = serializer.save()
        self._log_update(instance, old_snapshot)


@extend_schema(tags=['结算'])
class CarSettlementViewSet(BaseSettlementViewSet):
    """汽车结算 API"""
    queryset = CarSettlement.objects.select_related('project', 'fee_type', 'created_by')
    serializer_class = CarSettlementSerializer
    filterset_class = CarSettlementFilter
    LOG_TABLE_NAME = 'car_settlements'
    PERM_MODULE = 'car_settlements'


@extend_schema(tags=['结算'])
class BikeSettlementViewSet(BaseSettlementViewSet):
    """单车结算 API"""
    queryset = BikeSettlement.objects.select_related('project', 'fee_type', 'created_by')
    serializer_class = BikeSettlementSerializer
    filterset_class = BikeSettlementFilter
    LOG_TABLE_NAME = 'bike_settlements'
    PERM_MODULE = 'bike_settlements'
