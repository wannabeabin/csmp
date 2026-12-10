"""项目投入：只出不进，不关联合同。"""
from __future__ import annotations

from django.conf import settings
from django.db import models

from .base import INVESTMENT_INDEX_FIELDS, TimeStampedModel, indexes, money_field


class InvestmentFields(TimeStampedModel):
    investment_type = models.ForeignKey("csmp.BusinessType", on_delete=models.PROTECT, related_name="+")
    amount = money_field()
    paid_date = models.DateField(null=True, blank=True)
    payee_name = models.CharField(max_length=200, null=True, blank=True)
    payee_bank_name = models.CharField(max_length=200, null=True, blank=True)
    payee_bank_account = models.CharField(max_length=50, null=True, blank=True)
    payer_name = models.CharField(max_length=200, null=True, blank=True)
    payer_bank_name = models.CharField(max_length=200, null=True, blank=True)
    payer_bank_account = models.CharField(max_length=50, null=True, blank=True)
    payment_method = models.CharField(max_length=20, null=True, blank=True)
    payment_reference = models.CharField(max_length=100, null=True, blank=True)
    remark = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        abstract = True


class CarProjectInvestment(InvestmentFields):
    project = models.ForeignKey(
        "csmp.CarProject", on_delete=models.PROTECT, db_column="project_ref", related_name="+"
    )

    class Meta:
        db_table = "car_project_investments"
        indexes = indexes(*INVESTMENT_INDEX_FIELDS)


class BikeProjectInvestment(InvestmentFields):
    project = models.ForeignKey(
        "csmp.BikeProject", on_delete=models.PROTECT, db_column="project_ref", related_name="+"
    )

    class Meta:
        db_table = "bike_project_investments"
        indexes = indexes(*INVESTMENT_INDEX_FIELDS)
