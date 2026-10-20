from django.urls import path, include
from rest_framework.permissions import AllowAny
from rest_framework.routers import DefaultRouter
from .api_views import (
    CarProjectViewSet,
    BikeProjectViewSet,
    CarContractViewSet,
    BikeContractViewSet,
    CarSettlementViewSet,
    BikeSettlementViewSet,
    CarProjectInvestmentViewSet,
    BikeProjectInvestmentViewSet,
    ProjectDocumentViewSet,
    MiscellaneousRecordViewSet,
    DashboardViewSet,
    BusinessPartnerViewSet,
    OperationLogViewSet,
)
from .auth_api import LoginView, LogoutView, UserInfoView
from .warning_api import ContractExpiryWarningView
from .import_export_api import TemplateDownloadView, ImportView, ExportView
from .settlement_sheet_api import SettlementSheetView, SettlementTemplateListView
from .meta_api import (
    SettlementFeeTypeOptionsView, PermissionMetaView,
    OperationLogTableMetaView, PermissionMatrixMetaView, HealthView,
)
from django.conf import settings
from drf_spectacular.views import (
    SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView,
)
from .user_api import UserViewSet
from .role_api import RoleViewSet
from .password_reset_api import (
    PasswordResetRequestView,
    PasswordResetListView,
    PasswordResetHandleView,
)

router = DefaultRouter()

# 项目管理
router.register(r'car-projects', CarProjectViewSet, basename='car-project')
router.register(r'bike-projects', BikeProjectViewSet, basename='bike-project')

# 合同管理
router.register(r'car-contracts', CarContractViewSet, basename='car-contract')
router.register(r'bike-contracts', BikeContractViewSet, basename='bike-contract')

# 结算管理
router.register(r'car-settlements', CarSettlementViewSet, basename='car-settlement')
router.register(r'bike-settlements', BikeSettlementViewSet, basename='bike-settlement')

# 项目投入
router.register(r'car-investments', CarProjectInvestmentViewSet, basename='car-investment')
router.register(r'bike-investments', BikeProjectInvestmentViewSet, basename='bike-investment')

# 项目文件
router.register(r'project-documents', ProjectDocumentViewSet, basename='project-document')

# 杂项备查
router.register(r'misc-records', MiscellaneousRecordViewSet, basename='misc-record')

# 往来单位
router.register(r'business-partners', BusinessPartnerViewSet, basename='business-partner')

# 操作日志
router.register(r'operation-logs', OperationLogViewSet, basename='operation-log')

# 首页看板
router.register(r'dashboard', DashboardViewSet, basename='dashboard')

# 用户管理
router.register(r'users', UserViewSet, basename='user')

# 角色管理
router.register(r'roles', RoleViewSet, basename='role')

urlpatterns = [
    # 健康检查（无需认证，供探活）
    path('health/', HealthView.as_view(), name='health'),

    # 认证
    path('auth/login/', LoginView.as_view(), name='auth-login'),
    path('auth/logout/', LogoutView.as_view(), name='auth-logout'),
    path('auth/userinfo/', UserInfoView.as_view(), name='auth-userinfo'),

    # 合同到期预警
    path('warning/contract-expiry/', ContractExpiryWarningView.as_view(), name='warning-contract-expiry'),

    # 选项字典
    path('meta/settlement-fee-types/', SettlementFeeTypeOptionsView.as_view(), name='meta-settlement-fee-types'),
    path('meta/permissions/', PermissionMetaView.as_view(), name='meta-permissions'),
    path('meta/log-tables/', OperationLogTableMetaView.as_view(), name='meta-log-tables'),
    path('meta/permission-matrix/', PermissionMatrixMetaView.as_view(), name='meta-permission-matrix'),

    # 导入导出
    path('<str:data_type>/template/', TemplateDownloadView.as_view(), name='template-download'),
    path('<str:data_type>/import/', ImportView.as_view(), name='data-import'),
    path('<str:data_type>/export/', ExportView.as_view(), name='data-export'),
    path('<str:data_type>/settlement-sheet/', SettlementSheetView.as_view(), name='settlement-sheet'),
    path('settlement-templates/', SettlementTemplateListView.as_view(), name='settlement-templates'),

    # 密码重置
    path('password-reset/request/', PasswordResetRequestView.as_view(), name='password-reset-request'),
    path('password-reset/list/', PasswordResetListView.as_view(), name='password-reset-list'),
    path('password-reset/<int:pk>/handle/', PasswordResetHandleView.as_view(), name='password-reset-handle'),

    # DRF Router 兜底路由必须放在最后，避免自定义 <str:data_type> 路径被 detail 路由抢先匹配
    path('', include(router.urls)),
]

# API 文档：内网默认开启；公网部署可设 API_DOCS_ENABLED=false 关闭
if getattr(settings, 'API_DOCS_ENABLED', True):
    urlpatterns += [
        path('schema/', SpectacularAPIView.as_view(
            permission_classes=[AllowAny], authentication_classes=[],
        ), name='schema'),
        path('docs/', SpectacularSwaggerView.as_view(
            url_name='schema', permission_classes=[AllowAny], authentication_classes=[],
        ), name='swagger-ui'),
        path('redoc/', SpectacularRedocView.as_view(
            url_name='schema', permission_classes=[AllowAny], authentication_classes=[],
        ), name='redoc'),
    ]
