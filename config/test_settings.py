"""测试专用配置：只替换密码哈希器以缩短测试时间，其余与生产配置一致。"""
from .settings import *  # noqa: F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
