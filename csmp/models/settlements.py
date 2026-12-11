"""结算：唯一带「是否已付」的单据，与投入共有收付方六列。"""
from __future__ import annotations

from django.conf import settings
from django.db import models

from .base import SETTLEMENT_INDEX_FIELDS, TimeStampedModel, indexes, money_field


class SettlementFields(TimeStampedModel):
    period_start = models.DateField()
    period_end = models.DateField()
    fee_type = models.ForeignKey("csmp.BusinessType", on_delete=models.PROTECT, related_name="+")
    amount = money_field()
    payee_name = models.CharField(max_length=200, null=True, blank=True)
    payee_bank_name = models.CharField(max_length=200, null=True, blank=True)
    payee_bank_account = models.CharField(max_length=50, null=True, blank=True)
    is_paid = models.BooleanField(default=False)
    paid_date = models.DateField(null=True, blank=True)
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


class CarSettlement(SettlementFields):
    project = models.ForeignKey(
        "csmp.CarProject", on_delete=models.PROTECT, db_column="project_ref", related_name="+"
    )
    contract = models.ForeignKey(
        "csmp.CarContract", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        db_table = "car_settlements"
        indexes = indexes(*SETTLEMENT_INDEX_FIELDS)


class BikeSettlement(SettlementFields):
    project = models.ForeignKey(
        "csmp.BikeProject", on_delete=models.PROTECT, db_column="project_ref", related_name="+"
    )
    contract = models.ForeignKey(
        "csmp.BikeContract", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        db_table = "bike_settlements"
        indexes = indexes(*SETTLEMENT_INDEX_FIELDS)
