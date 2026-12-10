"""限流：固定窗口，按自然分钟对齐（AC-16、Q-16）。"""
from __future__ import annotations

import time

from django.core.cache import cache
from rest_framework.throttling import BaseThrottle

from csmp.net import get_client_ip


class FixedWindowThrottle(BaseThrottle):
    scope = "default"
    num_requests = 60

    def get_ident(self, request) -> str:
        return get_client_ip(request) or "unknown"

    def allow_request(self, request, view) -> bool:
        now = int(time.time())
        window = now // 60
        key = f"throttle:{self.scope}:{self.get_ident(request)}:{window}"
        count = cache.get(key, 0) + 1
        if count > self.num_requests:
            self._wait = 60 - (now % 60)
            return False
        cache.set(key, count, 60)
        self._wait = None
        return True

    def wait(self):
        return getattr(self, "_wait", None)


class LoginThrottle(FixedWindowThrottle):
    scope = "login"
    num_requests = 10


class PasswordResetThrottle(FixedWindowThrottle):
    scope = "password_reset"
    num_requests = 5


class AnonThrottle(FixedWindowThrottle):
    scope = "anon"
    num_requests = 120

    def allow_request(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            return True
        if request.path in ("/api/auth/login/", "/api/password-reset/request/"):
            return True
        return super().allow_request(request, view)
