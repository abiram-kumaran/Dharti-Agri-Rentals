"""Auth, health, settings and audit-log views. Views only parse + call a service/selector."""

from __future__ import annotations

import hashlib

from apps.accounts.api.serializers import AuditLogSerializer, LoginSerializer, UserSerializer
from apps.accounts.models import AppSetting
from apps.accounts.selectors import list_audit_logs
from apps.accounts.services import update_settings
from apps.common.errors import Forbidden, Unauthenticated
from apps.common.pagination import DefaultPagination
from apps.common.permissions import require_role
from django.contrib.auth import authenticate
from django.db import connection
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken


class LoginRateThrottle(SimpleRateThrottle):
    """Throttle login attempts 5/min per IP+phone (docs/05)."""

    scope = "login"

    def get_cache_key(self, request, view):
        raw_phone = ""
        if isinstance(request.data, dict):
            raw_phone = str(request.data.get("phone") or "").strip()[:32]
        digest = hashlib.sha256(raw_phone.encode("utf-8", "ignore")).hexdigest()[:16]
        ident = f"{self.get_ident(request)}:{digest}"
        return self.cache_format % {"scope": self.scope, "ident": ident}


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [LoginRateThrottle]

    @extend_schema(request=LoginSerializer, responses={200: dict})
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]
        password = serializer.validated_data["password"]
        user = authenticate(request=request, username=phone, password=password)
        if user is None or not user.is_active:
            raise Unauthenticated("Invalid phone number or password.")
        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": UserSerializer(user).data,
            }
        )


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: UserSerializer})
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class HealthView(APIView):
    """Unauthenticated health probe: DB ping + worker heartbeat (docs/02)."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: dict})
    def get(self, request):
        db_ok = True
        db_error = ""
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception as exc:  # health probe reports, never raises
            db_ok = False
            db_error = exc.__class__.__name__
        heartbeat = (
            AppSetting.objects.filter(key="WORKER_HEARTBEAT")
            .values_list("value", flat=True)
            .first()
        )
        healthy = db_ok
        body = {
            "status": "ok" if healthy else "degraded",
            "db": "ok" if db_ok else f"error: {db_error}",
            "worker_last_seen": heartbeat,
            "time": timezone.now().isoformat(),
        }
        return Response(body, status=200 if healthy else 503)


class SettingsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: dict})
    def get(self, request):
        require_role(request.user, "OWNER")
        items = [
            {"key": s.key, "value": s.value, "description": s.description}
            for s in AppSetting.objects.exclude(key="WORKER_HEARTBEAT").order_by("key")
        ]
        return Response({"results": items})

    @extend_schema(request=dict, responses={200: dict})
    def patch(self, request):
        if not request.user.is_authenticated or request.user.role != "OWNER":
            raise Forbidden("Only the owner can change settings.")
        updated = update_settings(request.user, request.data)
        return Response({"updated": updated})


class AuditLogView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: AuditLogSerializer(many=True)})
    def get(self, request):
        require_role(request.user, "OWNER")
        qs = list_audit_logs(
            entity=request.query_params.get("entity"),
            entity_id=request.query_params.get("id") or request.query_params.get("entity_id"),
        )
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(AuditLogSerializer(page, many=True).data)


class FeatureFlagsView(APIView):
    """Read-only feature flag probe (no PII). All PE flags default OFF."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: dict})
    def get(self, request):
        from apps.accounts.features import get_feature_flags

        return Response(get_feature_flags())
