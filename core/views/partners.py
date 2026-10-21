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
        """除下拉接口外，全部动作统一走细粒度权限校验

        下拉接口（active）保持登录即可调用，但只下发 id 与名称，
        且同样经过数据范围裁剪 —— 结算表单需要选收款方，不该因此
        让无往来单位权限的人读到开户行与账号。
        """
        if self.action == 'active':
            return [IsAuthenticated()]
        return [IsAuthenticated(), HasModelPermission()]

    @action(detail=False, methods=['get'])
    def active(self, request):
        """获取启用的往来单位列表（下拉用）

        刻意只返回 id / 名称 / 简称 / 账户标签：银行账号属于敏感信息，
        完整列表请走 /business-partners/（需要 partners.view 权限）。
        """
        partners = self.get_queryset().filter(is_active=True).order_by('name')
        return Response([
            {
                'id': p.id,
                'name': p.name,
                'short_name': p.short_name,
                'account_label': p.account_label,
            }
            for p in partners
        ])
