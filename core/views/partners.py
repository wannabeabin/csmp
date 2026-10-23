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
    status,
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
    search_fields = ['name', 'credit_code', 'bank_account']
    ordering_fields = ['name', 'created_at']
    ordering = ['name']
    LOG_TABLE_NAME = 'business_partners'
    LOG_DESC_FIELDS = ['name']

    EXPORT_COLUMNS = [
        ('name', '公司名称'),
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

    def destroy(self, request, *args, **kwargs):
        """往来单位是主数据，只允许停用，不提供删除

        8 张业务表通过 SET_NULL 引用本表：删掉一条单位记录，
        历史结算与投入的收款方/支付方会被静默清空，已付款单据
        再也查不到付给了谁。这里直接拒绝删除，停用即可达到
        「新单不可选」的目的。
        """
        return Response(
            {'error': '往来单位不允许删除；如不再合作，请编辑并停用'},
            status=status.HTTP_400_BAD_REQUEST,
        )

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

        结算表单选中收款方后要带出开户行与账号，所以有 partners.view
        的用户返回完整信息；没有该权限的用户只给 id 与名称，
        避免「能录结算」顺带获得全部公司的银行账号。
        """
        from ..rbac import has_action

        show_bank = has_action(request.user, 'partners', 'view')
        partners = self.get_queryset().filter(is_active=True).order_by('name')

        data = []
        for partner in partners:
            item = {
                'id': partner.id,
                'name': partner.name,
            }
            if show_bank:
                item['bank_name'] = partner.bank_name
                item['bank_account'] = partner.bank_account
            data.append(item)
        return Response(data)
