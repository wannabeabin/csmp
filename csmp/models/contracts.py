"""合同：押金约定金额与设备数量的唯一承载表，支持跨站点批量。"""
from __future__ import annotations

import datetime

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from .base import CONTRACT_INDEX_FIELDS, AttachmentFields, TimeStampedModel, indexes, money_field


class ContractFields(TimeStampedModel, AttachmentFields):
    contract_code = models.CharField(max_length=50)
    contract_name = models.CharField(max_length=200, null=True, blank=True)
    contract_type = models.ForeignKey("csmp.BusinessType", on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        max_length=20,
        choices=[("进行中", "进行中"), ("已终止", "已终止")],
        default="进行中",
    )
    device_count = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    party_a = models.CharField(max_length=100, null=True, blank=True)
    party_b = models.CharField(max_length=100, null=True, blank=True)
    party_c = models.CharField(max_length=100, null=True, blank=True)
    sign_date = models.DateField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(default=datetime.date(2099, 12, 31))
    deposit_amount = money_field()
    remark = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        abstract = True


class CarContract(ContractFields):
    project = models.ForeignKey(
        "csmp.CarProject", on_delete=models.PROTECT, db_column="project_ref", related_name="+"
    )

    class Meta:
        db_table = "car_contracts"
        constraints = [
            models.UniqueConstraint(
                fields=["project", "contract_code"], name="uniq_car_contract_code_per_project"
            )
        ]
        indexes = indexes(*CONTRACT_INDEX_FIELDS)


class BikeContract(ContractFields):
    project = models.ForeignKey(
        "csmp.BikeProject", on_delete=models.PROTECT, db_column="project_ref", related_name="+"
    )

    class Meta:
        db_table = "bike_contracts"
        constraints = [
            models.UniqueConstraint(
                fields=["project", "contract_code"], name="uniq_bike_contract_code_per_project"
            )
        ]
        indexes = indexes(*CONTRACT_INDEX_FIELDS)
