from apps.accounts.api.employee_views import (
    EmployeeLeaveView,
    EmployeeListView,
    EmployeeStatusView,
    ManagerCreateView,
    ManagerDetailView,
    MechanicCreateView,
    MechanicDetailView,
    OperatorEmployeeCreateView,
    OperatorEmployeeDetailView,
)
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
    path("employees", EmployeeListView.as_view(), name="employees"),
    path("employees/managers", ManagerCreateView.as_view(), name="employee-manager-create"),
    path(
        "employees/managers/<int:pk>",
        ManagerDetailView.as_view(),
        name="employee-manager-detail",
    ),
    path("employees/mechanics", MechanicCreateView.as_view(), name="employee-mechanic-create"),
    path(
        "employees/mechanics/<int:pk>",
        MechanicDetailView.as_view(),
        name="employee-mechanic-detail",
    ),
    path(
        "employees/operators",
        OperatorEmployeeCreateView.as_view(),
        name="employee-operator-create",
    ),
    path(
        "employees/operators/<int:pk>",
        OperatorEmployeeDetailView.as_view(),
        name="employee-operator-detail",
    ),
    path(
        "employees/<int:pk>/status",
        EmployeeStatusView.as_view(),
        name="employee-status",
    ),
    path(
        "employees/<int:pk>/leave",
        EmployeeLeaveView.as_view(),
        name="employee-leave",
    ),
]
