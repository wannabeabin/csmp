"""无状态令牌：JWT 不落库，携带密码指纹与待改密标记（AC-03、AC-04a、AC-15a）。"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone as dt_timezone

import jwt
from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from csmp.models import User

INITIAL_PASSWORD = "123456"
TOKEN_LIFETIME = timedelta(hours=6)
FINGERPRINT_LENGTH = 16


def password_fingerprint(user: User) -> str:
    return hashlib.sha256(user.password.encode("utf-8")).hexdigest()[:FINGERPRINT_LENGTH]


def issue_token(user: User) -> str:
    now = datetime.now(dt_timezone.utc)
    payload = {
        "sub": str(user.pk),
        "pwd": password_fingerprint(user),
        "mcp": user.check_password(INITIAL_PASSWORD),
        "iat": int(now.timestamp()),
        "exp": int((now + TOKEN_LIFETIME).timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def decode_token(raw: str) -> dict:
    return jwt.decode(raw, settings.SECRET_KEY, algorithms=["HS256"])


def _touch_last_active(user: User) -> None:
    now = timezone.now()
    cutoff = now - timedelta(minutes=1)
    User.objects.filter(pk=user.pk).filter(
        Q(last_active_at__isnull=True) | Q(last_active_at__lt=cutoff)
    ).update(last_active_at=now)
    user.last_active_at = now


class TokenAuthentication(BaseAuthentication):
    def authenticate_header(self, request) -> str:
        # 不声明时 DRF 会把 401 降级成 403（AP-03 要求未认证返回 401）
        return "Token"

    def authenticate(self, request):
        header = request.headers.get("Authorization")
        if not header:
            return None
        parts = header.split()
        if len(parts) != 2 or parts[0] != "Token":
            raise AuthenticationFailed("登录已过期，请重新登录")
        try:
            payload = decode_token(parts[1])
        except jwt.InvalidTokenError:
            raise AuthenticationFailed("登录已过期，请重新登录")

        user = User.objects.filter(pk=payload.get("sub")).first()
        if user is None:
            raise AuthenticationFailed("登录已过期，请重新登录")
        if not user.is_active:
            raise PermissionDenied("账号已停用")
        if payload.get("pwd") != password_fingerprint(user):
            raise AuthenticationFailed("登录已过期，请重新登录")

        _touch_last_active(user)
        return user, payload
