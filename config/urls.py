from django.urls import include, path

urlpatterns = [
    path("api/", include("csmp.urls")),
]

# 自定义错误处理必须定义在根 URLconf，而不是 settings
handler404 = "csmp.errors.not_found"
handler500 = "csmp.errors.server_error"
