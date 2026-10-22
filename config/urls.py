"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve
from django.http import HttpResponse


# 前端首页缓存：每次请求都读盘没有必要，按文件修改时间失效
_frontend_cache = {'mtime': None, 'html': None}


def serve_frontend(request):
    """返回前端 index.html，支持 Vue Router 前端路由"""
    index_path = settings.FRONTEND_DIST / 'index.html'
    if not index_path.exists():
        return HttpResponse('前端未构建，请先运行构建命令。', content_type='text/plain', status=503)

    mtime = index_path.stat().st_mtime
    if _frontend_cache['mtime'] != mtime:
        _frontend_cache['html'] = index_path.read_text(encoding='utf-8')
        _frontend_cache['mtime'] = mtime
    return HttpResponse(_frontend_cache['html'], content_type='text/html')


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('core.urls')),
]

# 媒体文件（仅开发环境；生产请由 Nginx 或下载接口提供）
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# 静态资源（前端 JS/CSS + admin 样式）
#
# 优先用 collectstatic 的产物（STATIC_ROOT）：那里同时包含 Django admin
# 的样式，只指向前端 dist 会让 /admin/ 变成无样式页面。
# 没跑过 collectstatic 时回退到前端构建目录，至少业务页面能用。
frontend_static = settings.FRONTEND_DIST / 'static'
static_root = settings.STATIC_ROOT
_has_collected = static_root.exists() and any(static_root.iterdir())

if _has_collected:
    urlpatterns += [
        re_path(r'^static/(?P<path>.*)$', serve, {'document_root': str(static_root)}),
    ]
elif frontend_static.exists():
    urlpatterns += [
        re_path(r'^static/(?P<path>.*)$', serve, {'document_root': str(frontend_static)}),
    ]

# 前端 SPA catch-all（所有非 API、非 admin 的路由都返回 index.html）
urlpatterns += [
    re_path(r'^(?!api/|admin/|media/|static/).*$', serve_frontend),
]
