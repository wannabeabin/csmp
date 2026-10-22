"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

# 服务启动前校验生产配置（migrate 等管理命令不受影响）
from config.startup import ensure_service_ready  # noqa: E402

ensure_service_ready()

application = get_wsgi_application()
