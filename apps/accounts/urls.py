from django.urls import path

from . import views

urlpatterns = [
    path("auth/login", views.LoginView.as_view(), name="auth-login"),
    path("auth/logout", views.LogoutView.as_view(), name="auth-logout"),
    path("auth/me", views.MeView.as_view(), name="auth-me"),
    path("users", views.UserListCreateView.as_view(), name="users"),
    path("users/<int:user_id>", views.UserDetailView.as_view(), name="user-detail"),
    path("users/<int:user_id>/password", views.UserPasswordView.as_view(), name="user-password"),
    path("users/<int:user_id>/access", views.UserAccessView.as_view(), name="user-access"),
]
