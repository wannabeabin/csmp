"""审计写入：失败吞掉，不影响业务（LG-08）。"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime
from decimal import Decimal

from django.db import models

from csmp.models import OperationLog
from csmp.net import get_client_ip

logger = logging.getLogger(__name__)


def _jsonable(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, models.Model):
        return value.pk
    return value


def diff_changes(old: dict, new: dict) -> dict:
    changes = {}
    for key, new_value in new.items():
        old_value = old.get(key)
        if old_value != new_value:
            changes[key] = {"old": _jsonable(old_value), "new": _jsonable(new_value)}
    return changes


def write_log(
    *,
    action: str,
    table_name: str,
    record_id: int,
    record_desc: str = "",
    changes: dict | None = None,
    user=None,
    username: str | None = None,
    request=None,
    ip_address: str | None = None,
) -> None:
    try:
        if user is None and request is not None:
            candidate = getattr(request, "user", None)
            if candidate is not None and getattr(candidate, "is_authenticated", False):
                user = candidate
        if username is None:
            username = user.username if user is not None else "匿名"
        if ip_address is None and request is not None:
            ip_address = get_client_ip(request)
        OperationLog.objects.create(
            user=user,
            username=username,
            action=action,
            table_name=table_name,
            record_id=record_id,
            record_desc=record_desc,
            changes=json.dumps(changes or {}, ensure_ascii=False),
            ip_address=ip_address,
        )
    except Exception:  # noqa: BLE001
        logger.exception("写审计日志失败，已忽略")
