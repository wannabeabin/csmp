"""客户端 IP：只在配置了可信代理层数时才解析 X-Forwarded-For（LG-09）。"""
from __future__ import annotations

from django.conf import settings


def get_client_ip(request) -> str | None:
    remote = request.META.get("REMOTE_ADDR")
    count = int(getattr(settings, "TRUSTED_PROXY_COUNT", 0) or 0)
    if count <= 0:
        return remote
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    parts = [item.strip() for item in forwarded.split(",") if item.strip()]
    if len(parts) >= count:
        return parts[-count]
    return remote
