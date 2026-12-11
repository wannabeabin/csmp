from django.urls import include, path

from csmp import views

urlpatterns = [
    path("health/", views.HealthView.as_view()),
    path("auth/login/", views.LoginView.as_view()),
    path("auth/logout/", views.LogoutView.as_view()),
    path("auth/userinfo/", views.UserInfoView.as_view()),
    path("users/", views.UsersView.as_view()),
    path("users/options/", views.UsersOptionsView.as_view()),
    path("users/<int:pk>/", views.UserDetailView.as_view()),
    path("password-reset/request/", views.PasswordResetRequestView.as_view()),
    path("password-reset/list/", views.PasswordResetListView.as_view()),
    path("password-reset/<int:pk>/", views.PasswordResetDetailView.as_view()),
    path("password-reset/<int:pk>/handle/", views.PasswordResetHandleView.as_view()),
    path("", include("csmp.api.router")),
]
