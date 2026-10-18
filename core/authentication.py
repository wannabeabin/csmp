"""
带有效期校验的 Token 认证

DRF 内置的 Token 一旦签发就永久有效，令牌泄露等同于永久凭据。
这里在认证阶段补一层签发时间校验，超过 TOKEN_TTL_DAYS 即视为过期，
同时删除该令牌，强制用户重新登录。
"""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed


class ExpiringTokenAuthentication(TokenAuthentication):
    """Token 认证 + 有效期校验"""

    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)

        ttl_days = getattr(settings, 'TOKEN_TTL_DAYS', 30)
        # ttl_days <= 0 表示不限制有效期
        if ttl_days and ttl_days > 0:
            if token.created < timezone.now() - timedelta(days=ttl_days):
                token.delete()
                raise AuthenticationFailed('登录已过期，请重新登录')

        return user, token
