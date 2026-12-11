"""到期预警路由，由 csmp.api.router 自动发现。"""
from django.urls import path

from .warnings import ContractExpiryWarningView

urlpatterns = [
    path("warning/contract-expiry/", ContractExpiryWarningView.as_view()),
]
