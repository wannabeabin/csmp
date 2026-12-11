"""Django 配置。所有部署差异走环境变量，不写死在代码里。"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_list(name: str, default: str = "") -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


SECRET_KEY = os.environ.get("CSMP_SECRET_KEY", "dev-only-insecure-key-change-in-production")
DEBUG = os.environ.get("CSMP_DEBUG", "0") == "1"
ALLOWED_HOSTS = _env_list("CSMP_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    # 部署脚本 start 第 6 步 collectstatic 需要 staticfiles（不引入 admin）
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "csmp",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
APPEND_SLASH = False

TEMPLATES: list[dict] = []

if os.environ.get("CSMP_DB_ENGINE") == "postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("CSMP_DB_NAME", "csmp_test"),
            "USER": os.environ.get("CSMP_DB_USER", "postgres"),
            "PASSWORD": os.environ.get("CSMP_DB_PASSWORD", ""),
            "HOST": os.environ.get("CSMP_DB_HOST", "127.0.0.1"),
            "PORT": os.environ.get("CSMP_DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.environ.get("CSMP_DB_PATH", str(BASE_DIR / "var" / "db.sqlite3")),
        }
    }
(BASE_DIR / "var").mkdir(exist_ok=True)

AUTH_USER_MODEL = "csmp.User"
AUTH_PASSWORD_VALIDATORS: list[dict] = []

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MEDIA_ROOT = Path(os.environ.get("CSMP_MEDIA_ROOT", str(BASE_DIR / "media")))
MEDIA_URL = "/media/"
MEDIA_ROOT.mkdir(parents=True, exist_ok=True)

# 静态资源：仅供部署脚本 collectstatic 使用（前端不在本期范围）
STATIC_URL = "/static/"
STATIC_ROOT = Path(os.environ.get("CSMP_STATIC_ROOT", str(BASE_DIR / "staticfiles")))

# 可信代理层数：0 表示不信任 X-Forwarded-For（AC-16、LG-09、Q-08）
TRUSTED_PROXY_COUNT = int(os.environ.get("CSMP_TRUSTED_PROXY_COUNT", "0"))

CORS_ALLOWED_ORIGINS = _env_list("CSMP_CORS_ORIGINS")
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_CREDENTIALS = False
CORS_ALLOW_HEADERS = [
    "authorization",
    "content-type",
    "accept",
    "origin",
    "x-requested-with",
]
CORS_ALLOW_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["csmp.auth.TokenAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["csmp.permissions.IsAuthenticatedNotPending"],
    "DEFAULT_PAGINATION_CLASS": "csmp.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "csmp.errors.csmp_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": ["csmp.throttles.AnonThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "login": "10/min",
        "password_reset": "5/min",
        "anon": "120/min",
    },
    "DATETIME_FORMAT": "iso-8601",
    "DATE_FORMAT": "%Y-%m-%d",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "csmp-throttle",
    }
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
}

handler404 = "csmp.errors.not_found"
handler500 = "csmp.errors.server_error"
