"""类型字典路由，由 csmp.api.router 自动发现。"""
from django.urls import path

from .types import BusinessTypeDetailView, BusinessTypeListView, BusinessTypeOptionsView

urlpatterns = [
    path("business-types/", BusinessTypeListView.as_view()),
    path("business-types/<int:pk>/", BusinessTypeDetailView.as_view()),
    path("meta/business-types/", BusinessTypeOptionsView.as_view()),
]
