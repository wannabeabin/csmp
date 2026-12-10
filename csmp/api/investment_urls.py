"""项目投入路由，由 csmp.api.router 自动发现。"""
from django.urls import path

from .investments import (
    BikeInvestmentDetailView,
    BikeInvestmentListView,
    CarInvestmentDetailView,
    CarInvestmentListView,
)

urlpatterns = [
    path("car-investments/", CarInvestmentListView.as_view()),
    path("car-investments/<int:pk>/", CarInvestmentDetailView.as_view()),
    path("bike-investments/", BikeInvestmentListView.as_view()),
    path("bike-investments/<int:pk>/", BikeInvestmentDetailView.as_view()),
]
