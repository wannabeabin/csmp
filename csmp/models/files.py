"""项目文件与杂项备查：共用附件机制。"""
from __future__ import annotations

from django.conf import settings
from django.db import models

from .base import (
    MISC_INDEX_FIELDS,
    PROJECT_FILE_INDEX_FIELDS,
    AttachmentFields,
    TimeStampedModel,
    indexes,
)


class ProjectFileFields(TimeStampedModel, AttachmentFields):
    file_type = models.ForeignKey("csmp.BusinessType", on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=200)
    file_no = models.CharField(max_length=50, null=True, blank=True)
    party_a = models.CharField(max_length=100, null=True, blank=True)
    party_b = models.CharField(max_length=100, null=True, blank=True)
    party_c = models.CharField(max_length=100, null=True, blank=True)
    file_date = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    remark = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        abstract = True


class CarProjectFile(ProjectFileFields):
    project = models.ForeignKey(
        "csmp.CarProject", on_delete=models.PROTECT, db_column="project_ref", related_name="+"
    )

    class Meta:
        db_table = "car_project_files"
        indexes = indexes(*PROJECT_FILE_INDEX_FIELDS)


class BikeProjectFile(ProjectFileFields):
    project = models.ForeignKey(
        "csmp.BikeProject", on_delete=models.PROTECT, db_column="project_ref", related_name="+"
    )

    class Meta:
        db_table = "bike_project_files"
        indexes = indexes(*PROJECT_FILE_INDEX_FIELDS)


class MiscRecord(TimeStampedModel, AttachmentFields):
    record_type = models.ForeignKey("csmp.BusinessType", on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=200)
    record_no = models.CharField(max_length=50, null=True, blank=True)
    party_a = models.CharField(max_length=100, null=True, blank=True)
    party_b = models.CharField(max_length=100, null=True, blank=True)
    party_c = models.CharField(max_length=100, null=True, blank=True)
    sign_date = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    remark = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        db_table = "misc_records"
        indexes = indexes(*MISC_INDEX_FIELDS)
