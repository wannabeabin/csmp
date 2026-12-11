"""权限：登录即可用；待改密账号只放行白名单端点。"""
from __future__ import annotations

from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.permissions import BasePermission


def _ensure_logged_in(request):
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        raise NotAuthenticated("请先登录")
    return user


def _ensure_password_changed(request, view):
    if getattr(view, "allow_pending_password_change", False):
        return
    payload = getattr(request, "auth", None) or {}
    if payload.get("mcp"):
        raise PermissionDenied("请先修改初始密码")


class IsAuthenticatedNotPending(BasePermission):
    def has_permission(self, request, view) -> bool:
        _ensure_logged_in(request)
        _ensure_password_changed(request, view)
        return True


class IsSuperUser(BasePermission):
    def has_permission(self, request, view) -> bool:
        user = _ensure_logged_in(request)
        _ensure_password_changed(request, view)
        if not user.is_superuser:
            raise PermissionDenied("需要超级管理员权限")
        return True
