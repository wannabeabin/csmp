"""合同管理路由，由 csmp.api.router 自动发现。"""
from django.urls import path

from .contracts import (
    BikeContractBatchCreateView,
    BikeContractBatchUpdateView,
    BikeContractByCodeView,
    BikeContractDetailView,
    BikeContractDownloadFileView,
    BikeContractListView,
    BikeContractUploadFileView,
    CarContractBatchCreateView,
    CarContractBatchUpdateView,
    CarContractByCodeView,
    CarContractDetailView,
    CarContractDownloadFileView,
    CarContractListView,
    CarContractUploadFileView,
)


def _line_urls(prefix, list_view, detail_view, batch_create, batch_update, by_code, upload, download):
    return [
        path(f"{prefix}-contracts/", list_view.as_view()),
        path(f"{prefix}-contracts/batch-create/", batch_create.as_view()),
        path(f"{prefix}-contracts/batch-update/", batch_update.as_view()),
        path(f"{prefix}-contracts/by-code/", by_code.as_view()),
        path(f"{prefix}-contracts/<int:pk>/upload-file/", upload.as_view()),
        path(f"{prefix}-contracts/<int:pk>/download-file/", download.as_view()),
        path(f"{prefix}-contracts/<int:pk>/", detail_view.as_view()),
    ]


urlpatterns = []
urlpatterns += _line_urls(
    "car",
    CarContractListView,
    CarContractDetailView,
    CarContractBatchCreateView,
    CarContractBatchUpdateView,
    CarContractByCodeView,
    CarContractUploadFileView,
    CarContractDownloadFileView,
)
urlpatterns += _line_urls(
    "bike",
    BikeContractListView,
    BikeContractDetailView,
    BikeContractBatchCreateView,
    BikeContractBatchUpdateView,
    BikeContractByCodeView,
    BikeContractUploadFileView,
    BikeContractDownloadFileView,
)
