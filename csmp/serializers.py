"""输出结构：登录用户、用户资源、密码重置申请。"""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone


def is_online(user) -> bool:
    if not user.is_active or not user.last_active_at:
        return False
    return user.last_active_at >= timezone.now() - timedelta(minutes=15)


def real_name_of(user) -> str:
    profile = getattr(user, "profile", None)
    if profile is not None and profile.real_name:
        return profile.real_name
    return user.username


def login_user_payload(user) -> dict:
    return {
        "id": user.pk,
        "username": user.username,
        "real_name": real_name_of(user),
        "email": user.email or "",
        "is_superuser": user.is_superuser,
    }


def user_payload(user, detailed: bool = False) -> dict:
    profile = getattr(user, "profile", None)
    data = {
        "id": user.pk,
        "username": user.username,
        "real_name": real_name_of(user),
        "email": user.email or "",
        "is_active": user.is_active,
        "is_superuser": user.is_superuser,
        "is_online": is_online(user),
    }
    if detailed:
        data["phone"] = profile.phone if profile else None
        data["department"] = profile.department if profile else None
    return data


def reset_request_payload(obj, detailed: bool = False) -> dict:
    requester = obj.requester
    data = {
        "id": obj.pk,
        "requester": requester.pk,
        "username": requester.username,
        "reason": obj.reason,
        "status": obj.status,
        "handle_remark": obj.handle_remark,
        "is_online": is_online(requester),
        "is_active": requester.is_active,
        "created_at": timezone.localtime(obj.created_at).isoformat(),
    }
    if detailed:
        data.update(
            {
                "handled_by": obj.handled_by_id,
                "handled_by_name": real_name_of(obj.handled_by) if obj.handled_by else "",
                "handled_at": timezone.localtime(obj.handled_at).isoformat() if obj.handled_at else None,
            }
        )
    return data
