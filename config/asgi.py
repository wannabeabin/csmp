"""
ASGI config for config project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

# 服务启动前校验生产配置（migrate 等管理命令不受影响）
from config.startup import ensure_service_ready  # noqa: E402

ensure_service_ready()

application = get_asgi_application()
