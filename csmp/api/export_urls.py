"""导出路由（EX-01 ~ EX-14），由 csmp.api.router 自动发现。

只注册 8.5 允许导出、且任务卡列出的 13 个端点。类型字典、用户管理、
密码重置申请**不注册导出**——访问返回 404（EX-14、AP-03a），不返回 405/401。
"""
from django.urls import path

from .exports import (
    BikeContractExportView,
    BikeInvestmentExportView,
    BikeProjectExportView,
    BikeProjectFileExportView,
    BikeSettlementExportView,
    BusinessPartnerExportView,
    CarContractExportView,
    CarInvestmentExportView,
    CarProjectExportView,
    CarProjectFileExportView,
    CarSettlementExportView,
    MiscRecordExportView,
    OperationLogExportView,
)

urlpatterns = [
    path("car-projects/export-excel/", CarProjectExportView.as_view()),
    path("bike-projects/export-excel/", BikeProjectExportView.as_view()),
    path("car-contracts/export-excel/", CarContractExportView.as_view()),
    path("bike-contracts/export-excel/", BikeContractExportView.as_view()),
    path("car-settlements/export-excel/", CarSettlementExportView.as_view()),
    path("bike-settlements/export-excel/", BikeSettlementExportView.as_view()),
    path("car-investments/export-excel/", CarInvestmentExportView.as_view()),
    path("bike-investments/export-excel/", BikeInvestmentExportView.as_view()),
    path("car-project-files/export-excel/", CarProjectFileExportView.as_view()),
    path("bike-project-files/export-excel/", BikeProjectFileExportView.as_view()),
    path("misc-records/export-excel/", MiscRecordExportView.as_view()),
    path("business-partners/export-excel/", BusinessPartnerExportView.as_view()),
    path("operation-logs/export-excel/", OperationLogExportView.as_view()),
]
