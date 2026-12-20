"""Common views: health check, version info."""

from __future__ import annotations

from django.conf import settings
from django.db import connection
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class HealthCheckView(APIView):
    """Health check endpoint for load balancers / Kubernetes probes."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request):
        # Check database connectivity
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            db_status = "healthy"
        except Exception:
            db_status = "unhealthy"

        return Response(
            {
                "status": "ok" if db_status == "healthy" else "degraded",
                "database": db_status,
                "debug": settings.DEBUG,
            }
        )
