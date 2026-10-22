"""服务启动前的生产配置校验

为什么不放在 settings.py：settings 在每条 manage.py 命令时都会被导入，
在那里 raise 会让 migrate / collectstatic 一律失败，现场表现就是
「数据库迁移失败」，真正的原因（密钥或主机名没配）反而被淹没。

放在 WSGI/ASGI 入口：manage.py 的管理命令照常执行，服务启动时仍然
强制校验，误上线的拦截效果不变。
"""
from django.core.exceptions import ImproperlyConfigured


def ensure_service_ready():
    """生产配置不完整时拒绝启动服务"""
    from django.conf import settings

    problems = getattr(settings, 'CONFIG_PROBLEMS', [])
    if problems:
        detail = '\n  - '.join(problems)
        raise ImproperlyConfigured(
            '服务无法启动，生产配置不完整：\n'
            f'  - {detail}\n\n'
            '提示：数据库迁移（manage.py migrate）不受此限制，'
            '可以先完成迁移再补齐配置。'
        )
