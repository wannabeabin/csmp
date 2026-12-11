"""往来单位路由，由 csmp.api.router 自动发现。

不注册 DELETE：方法本身不提供（BP-06），也不注册 export-excel（归 M10）。
"""
from django.urls import path

from .business_partners import (
    BusinessPartnerActiveView,
    BusinessPartnerDetailView,
    BusinessPartnerListView,
)

urlpatterns = [
    path("business-partners/", BusinessPartnerListView.as_view()),
    path("business-partners/active/", BusinessPartnerActiveView.as_view()),
    path("business-partners/<int:pk>/", BusinessPartnerDetailView.as_view()),
]
