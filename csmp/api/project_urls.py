"""项目管理路由，由 csmp.api.router 自动发现。"""
from django.urls import path

from .projects import (
    BikeProjectDetailView,
    BikeProjectListView,
    BikeProjectOptionsView,
    CarProjectDetailView,
    CarProjectListView,
    CarProjectOptionsView,
)

urlpatterns = [
    path("car-projects/", CarProjectListView.as_view()),
    path("car-projects/options/", CarProjectOptionsView.as_view()),
    path("car-projects/<int:pk>/", CarProjectDetailView.as_view()),
    path("bike-projects/", BikeProjectListView.as_view()),
    path("bike-projects/options/", BikeProjectOptionsView.as_view()),
    path("bike-projects/<int:pk>/", BikeProjectDetailView.as_view()),
]
