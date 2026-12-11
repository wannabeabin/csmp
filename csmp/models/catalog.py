"""公共支撑：类型字典、往来单位。"""
from __future__ import annotations

from django.db import models

from .base import TimeStampedModel, indexes


class BusinessType(TimeStampedModel):
    SCOPE_SETTLEMENT = "settlement"
    SCOPE_INVESTMENT = "investment"
    SCOPE_PROJECT_FILE = "project_file"
    SCOPE_MISC = "misc"
    SCOPE_CONTRACT = "contract"
    SCOPE_CHOICES = [
        (SCOPE_SETTLEMENT, "结算"),
        (SCOPE_INVESTMENT, "投入"),
        (SCOPE_PROJECT_FILE, "项目文件"),
        (SCOPE_MISC, "杂项备查"),
        (SCOPE_CONTRACT, "合同"),
    ]

    name = models.CharField(max_length=30)
    scope = models.CharField(max_length=20, choices=SCOPE_CHOICES, default=SCOPE_SETTLEMENT)
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    remark = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "business_types"
        constraints = [
            models.UniqueConstraint(fields=["name", "scope"], name="uniq_type_name_scope"),
        ]
        indexes = indexes("scope", "is_active", "sort_order", "created_at")


class BusinessPartner(TimeStampedModel):
    name = models.CharField(max_length=200)
    credit_code = models.CharField(max_length=50, null=True, blank=True)
    bank_name = models.CharField(max_length=200, null=True, blank=True)
    bank_account = models.CharField(max_length=50, null=True, blank=True)
    address = models.CharField(max_length=200, null=True, blank=True)
    phone = models.CharField(max_length=30, null=True, blank=True)
    contact_person = models.CharField(max_length=50, null=True, blank=True)
    remark = models.TextField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "business_partners"
        constraints = [
            models.UniqueConstraint(fields=["name", "bank_account"], name="uniq_partner_name_account"),
        ]
        indexes = indexes("is_active", "created_at")
