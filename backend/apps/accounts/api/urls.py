from apps.accounts.api.views import (
    AuditLogView,
    FeatureFlagsView,
    HealthView,
    LoginView,
    MeView,
    SettingsView,
)
from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

urlpatterns = [
    path("health", HealthView.as_view(), name="health"),
    path("features", FeatureFlagsView.as_view(), name="features"),
    path("auth/login", LoginView.as_view(), name="auth-login"),
    path("auth/refresh", TokenRefreshView.as_view(), name="auth-refresh"),
    path("auth/me", MeView.as_view(), name="auth-me"),
    path("settings", SettingsView.as_view(), name="settings"),
    path("audit-log", AuditLogView.as_view(), name="audit-log"),
]
