"""结算管理路由，由 csmp.api.router 自动发现。"""
from django.urls import path

from .settlements import (
    BikeSettlementDetailView,
    BikeSettlementListView,
    CarSettlementDetailView,
    CarSettlementListView,
)

urlpatterns = [
    path("car-settlements/", CarSettlementListView.as_view()),
    path("car-settlements/<int:pk>/", CarSettlementDetailView.as_view()),
    path("bike-settlements/", BikeSettlementListView.as_view()),
    path("bike-settlements/<int:pk>/", BikeSettlementDetailView.as_view()),
]
