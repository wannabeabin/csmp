"""操作日志：只读审计。"""
from __future__ import annotations

from django.conf import settings
from django.db import models


class OperationLog(models.Model):
    ACTION_CREATE = "create"
    ACTION_UPDATE = "update"
    ACTION_DELETE = "delete"
    ACTION_UPLOAD = "upload"
    ACTION_DOWNLOAD = "download"
    ACTION_CHOICES = [
        (ACTION_CREATE, "新增"),
        (ACTION_UPDATE, "修改"),
        (ACTION_DELETE, "删除"),
        (ACTION_UPLOAD, "上传"),
        (ACTION_DOWNLOAD, "下载"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    username = models.CharField(max_length=150)
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    table_name = models.CharField(max_length=50)
    record_id = models.BigIntegerField()
    record_desc = models.CharField(max_length=200, blank=True, default="")
    changes = models.TextField(blank=True, default="")
    ip_address = models.CharField(max_length=50, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "operation_logs"
        indexes = [
            models.Index(fields=["action"]),
            models.Index(fields=["created_at"]),
            models.Index(fields=["table_name", "record_id"]),
        ]
