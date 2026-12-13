"""操作日志路由，由 csmp.api.router 自动发现（不修改 csmp/urls.py）。

只注册只读端点：列表、详情与日志表名下拉（8.5 / LG-13）。
`by-table` 的查询能力由列表的 `?table_name=&record_id=` 承载（LG-12）；
`export-excel` 归 M10；写入、删除、清理对任何路径都不注册（LG-10）。
"""
from django.urls import path

from .operation_logs import LogTableOptionsView, OperationLogDetailView, OperationLogListView

urlpatterns = [
    path("operation-logs/", OperationLogListView.as_view()),
    path("operation-logs/<int:pk>/", OperationLogDetailView.as_view()),
    path("meta/log-tables/", LogTableOptionsView.as_view()),
]
