"""往来单位视图"""

from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..models import BusinessPartner
from ..permissions import HasModelPermission
from ..platform.audit import OperationLogMixin
from ..platform.excel import ExcelExportMixin
from ..platform.scoping import ScopedQuerysetMixin
from ..serializers import BusinessPartnerSerializer


# ============================================================
# 往来单位
# ============================================================

@extend_schema(tags=['往来单位'])
class BusinessPartnerViewSet(ExcelExportMixin, OperationLogMixin, ScopedQuerysetMixin, viewsets.ModelViewSet):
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

        本表不再被业务表引用，删掉不会破坏历史单据；但一条单位记录
        带着统一社会信用代码、地址、联系人等长期维护的信息，误删后
        要重新收集，而停用已经能达到「下拉里不再出现」的目的。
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

        结算/投入表单靠它一次性带出名称、开户行与账号，选完即写入单据的
        纯文本列，之后不再回查本表。因此有 partners.view 的用户返回完整
        信息；没有该权限的用户只给 id 与名称，避免「能录结算」顺带获得
        全部公司的银行账号。
        """
        from ..rbac import has_action

        show_bank = has_action(request.user, 'partners', 'view')
        # 下拉只服务于结算/投入的录入表单：没有任何一条业务线的写权限时
        # 不该借这个免权限接口读到全部往来单位名称（数据范围对主数据无意义，
        # partners 只支持 none/all，按范围过滤会把表单下拉直接变成空列表）。
        can_fill_business = any(
            has_action(request.user, module, action)
            for module in (
                'car_settlements', 'bike_settlements',
                'car_investments', 'bike_investments',
            )
            for action in ('view', 'create', 'update')
        )
        if not can_fill_business and not show_bank:
            return Response(
                {'error': '没有权限'},
                status=status.HTTP_403_FORBIDDEN,
            )

        # 不能复用 get_queryset()：没有 partners.view 的用户其范围是 none，
        # 查出来是空列表，结算/投入表单的收款方下拉会直接空白。
        # 往来单位是主数据、无项目归属，下拉只需要启用项，敏感字段已在
        # 下面按 show_bank 单独裁剪。
        partners = BusinessPartner.objects.filter(is_active=True).order_by('name')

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
