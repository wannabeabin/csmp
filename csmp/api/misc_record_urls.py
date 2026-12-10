"""杂项备查路由，由 csmp.api.router 自动发现（不修改 csmp/urls.py）。

只注册任务卡列出的四个端点：列表/详情/上传/下载。
导出 `export-excel` 归 M10，`remove-file` 对任何资源都不注册（FL-10）。
"""
from django.urls import path

from .misc_records import (
    MiscRecordDetailView,
    MiscRecordDownloadFileView,
    MiscRecordListView,
    MiscRecordUploadFileView,
)

urlpatterns = [
    path("misc-records/", MiscRecordListView.as_view()),
    path("misc-records/<int:pk>/", MiscRecordDetailView.as_view()),
    path("misc-records/<int:pk>/upload-file/", MiscRecordUploadFileView.as_view()),
    path("misc-records/<int:pk>/download-file/", MiscRecordDownloadFileView.as_view()),
]
