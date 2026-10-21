"""往来单位视图"""

from .common import (
    BusinessPartner,
    BusinessPartnerSerializer,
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


# ============================================================
# 往来单位
# ============================================================

@extend_schema(tags=['往来单位'])
class BusinessPartnerViewSet(OperationLogMixin, ScopedQuerysetMixin, viewsets.ModelViewSet):
    """往来单位管理"""
    permission_classes = [IsAuthenticated, HasModelPermission]
    PERM_MODULE = 'partners'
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
