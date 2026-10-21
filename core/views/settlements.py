"""结算视图"""

from .common import (
    BikeSettlement,
    BikeSettlementSerializer,
    CarSettlement,
    CarSettlementSerializer,
    DjangoFilterBackend,
    HasModelPermission,
    IsAuthenticated,
    OperationLogMixin,
    OrderingFilter,
    ScopedQuerysetMixin,
    SearchFilter,
    extend_schema,
    viewsets,
)


# ============================================================
# 结算 ViewSet 基类
# ============================================================

class BaseSettlementViewSet(OperationLogMixin, ScopedQuerysetMixin, viewsets.ModelViewSet):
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


@extend_schema(tags=['结算'])
class CarSettlementViewSet(BaseSettlementViewSet):
    """汽车结算 API"""
    queryset = CarSettlement.objects.select_related(
        'project', 'payee_partner', 'payer_partner', 'created_by',
    )
    serializer_class = CarSettlementSerializer
    LOG_TABLE_NAME = 'car_settlements'
    PERM_MODULE = 'car_settlements'


@extend_schema(tags=['结算'])
class BikeSettlementViewSet(BaseSettlementViewSet):
    """单车结算 API"""
    queryset = BikeSettlement.objects.select_related(
        'project', 'payee_partner', 'payer_partner', 'created_by',
    )
    serializer_class = BikeSettlementSerializer
    LOG_TABLE_NAME = 'bike_settlements'
    PERM_MODULE = 'bike_settlements'
