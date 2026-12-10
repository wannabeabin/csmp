"""项目文件路由，由 csmp.api.router 自动发现。"""
from django.urls import path

from .project_files import (
    BikeProjectFileDetailView,
    BikeProjectFileDownloadFileView,
    BikeProjectFileListView,
    BikeProjectFileUploadFileView,
    CarProjectFileDetailView,
    CarProjectFileDownloadFileView,
    CarProjectFileListView,
    CarProjectFileUploadFileView,
)

urlpatterns = [
    path("car-project-files/", CarProjectFileListView.as_view()),
    path("car-project-files/<int:pk>/", CarProjectFileDetailView.as_view()),
    path("car-project-files/<int:pk>/upload-file/", CarProjectFileUploadFileView.as_view()),
    path("car-project-files/<int:pk>/download-file/", CarProjectFileDownloadFileView.as_view()),
    path("bike-project-files/", BikeProjectFileListView.as_view()),
    path("bike-project-files/<int:pk>/", BikeProjectFileDetailView.as_view()),
    path("bike-project-files/<int:pk>/upload-file/", BikeProjectFileUploadFileView.as_view()),
    path("bike-project-files/<int:pk>/download-file/", BikeProjectFileDownloadFileView.as_view()),
]
