"""项目投入视图"""

from .common import (
    BikeProjectInvestment,
    BikeProjectInvestmentSerializer,
    CarProjectInvestment,
    CarProjectInvestmentSerializer,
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
# 项目投入 ViewSet 基类
# ============================================================

class BaseProjectInvestmentViewSet(OperationLogMixin, ScopedQuerysetMixin, viewsets.ModelViewSet):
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


@extend_schema(tags=['投入'])
class CarProjectInvestmentViewSet(BaseProjectInvestmentViewSet):
    """汽车项目投入 API"""
    queryset = CarProjectInvestment.objects.select_related(
        'project', 'payee_partner', 'payer_partner', 'created_by',
    )
    serializer_class = CarProjectInvestmentSerializer
    LOG_TABLE_NAME = 'car_project_investments'
    PERM_MODULE = 'car_investments'


@extend_schema(tags=['投入'])
class BikeProjectInvestmentViewSet(BaseProjectInvestmentViewSet):
    """单车项目投入 API"""
    queryset = BikeProjectInvestment.objects.select_related(
        'project', 'payee_partner', 'payer_partner', 'created_by',
    )
    serializer_class = BikeProjectInvestmentSerializer
    LOG_TABLE_NAME = 'bike_project_investments'
    PERM_MODULE = 'bike_investments'
