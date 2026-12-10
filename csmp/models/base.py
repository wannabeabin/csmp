"""公共字段与索引声明。"""
from __future__ import annotations

from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class AttachmentFields(models.Model):
    """附件四件套：非空，只能由上传环节写入。"""

    file_name = models.CharField(max_length=255)
    file_path = models.CharField(max_length=500)
    file_size = models.BigIntegerField()
    file_uploaded_at = models.DateTimeField()

    class Meta:
        abstract = True


def money_field() -> models.DecimalField:
    return models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0"))],
    )


def indexes(*fields: str) -> list[models.Index]:
    return [models.Index(fields=[field]) for field in fields]


PROJECT_INDEX_FIELDS = ("status", "city", "cooperation_mode", "project_name", "built_at", "end_at", "created_at")
CONTRACT_INDEX_FIELDS = ("contract_code", "status", "sign_date", "end_date", "created_at", "device_count")
SETTLEMENT_INDEX_FIELDS = ("is_paid", "period_start", "period_end", "amount", "created_at")
INVESTMENT_INDEX_FIELDS = ("paid_date", "amount", "created_at")
PROJECT_FILE_INDEX_FIELDS = ("file_date", "valid_until", "created_at")
MISC_INDEX_FIELDS = ("sign_date", "valid_until", "created_at")
