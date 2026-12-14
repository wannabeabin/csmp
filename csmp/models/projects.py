"""项目（站点）：汽、单两条线对称建表。"""
from __future__ import annotations

from django.conf import settings
from django.db import models

from .base import PROJECT_INDEX_FIELDS, TimeStampedModel, indexes


class ProjectBase(TimeStampedModel):
    STATUS_OPERATING = "运营中"
    STATUS_WITHDRAWN = "已撤场"
    STATUS_CHOICES = [
        (STATUS_OPERATING, "运营中"),
        (STATUS_WITHDRAWN, "已撤场"),
    ]

    project_id = models.CharField(max_length=50, unique=True)
    project_name = models.CharField(max_length=100)
    platform_tag = models.CharField(max_length=50, null=True, blank=True)
    cooperation_mode = models.CharField(max_length=30, null=True, blank=True)
    wechat_public = models.CharField(max_length=50, null=True, blank=True)
    operating_company = models.CharField(max_length=100, null=True, blank=True)
    province = models.CharField(max_length=30, null=True, blank=True)
    city = models.CharField(max_length=30, null=True, blank=True)
    district = models.CharField(max_length=30, null=True, blank=True)
    address = models.CharField(max_length=200, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPERATING)
    built_at = models.DateTimeField(null=True, blank=True)
    end_at = models.DateTimeField(null=True, blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    remark = models.TextField(null=True, blank=True)

    class Meta:
        abstract = True


class CarProject(ProjectBase):
    class Meta:
        db_table = "car_projects"
        indexes = indexes(*PROJECT_INDEX_FIELDS)


class BikeProject(ProjectBase):
    class Meta:
        db_table = "bike_projects"
        indexes = indexes(*PROJECT_INDEX_FIELDS)
