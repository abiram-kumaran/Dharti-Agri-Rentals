"""Reporting API views: dashboard, machines, dues, export CSV, fuel anomalies, alerts."""

from __future__ import annotations

from apps.common.errors import ValidationFailed
from apps.common.permissions import HasRole
from apps.reporting import selectors
from apps.reporting.api.serializers import ReportQuerySerializer
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

Staff = [IsAuthenticated, HasRole("OWNER", "MANAGER")]


def _query(request) -> dict:
    serializer = ReportQuerySerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class DashboardView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        query = _query(request)
        return Response(selectors.dashboard(query.get("range")))


class MachinesReportView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        query = _query(request)
        return Response(selectors.machine_report(query.get("range")))


class DuesReportView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        return Response(selectors.dues_api())


class ExportReportView(APIView):
    permission_classes = Staff

    @extend_schema(responses={(200, "text/csv"): OpenApiTypes.STR})
    def get(self, request):
        query = _query(request)
        metric = query.get("metric") or ""
        if not metric:
            raise ValidationFailed(fields={"metric": ["Provide a metric to export."]})
        fmt = request.query_params.get("format") or "csv"
        if fmt != "csv":
            raise ValidationFailed(fields={"format": ["Use format=csv."]})
        result = selectors.export_csv(metric, query.get("range"))
        response = HttpResponse(result["content"], content_type=result["content_type"])
        response["Content-Disposition"] = f'attachment; filename="{result["filename"]}"'
        return response


class FuelAnomaliesReportView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        return Response({"results": selectors.fuel_anomalies_report(flagged_only=True)})


class AlertsReportView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        query = _query(request)
        kind = query.get("kind") or None
        return Response({"results": selectors.alerts_report(kind=kind)})


class OdooContactsExportView(APIView):
    """F4 read-only Odoo res.partner CSV export (gated by FEATURE_ODOO_EXPORT)."""

    permission_classes = Staff

    @extend_schema(responses={(200, "text/csv"): OpenApiTypes.STR})
    def get(self, request):
        from apps.accounts.features import is_feature_enabled
        from apps.common.errors import Forbidden
        from apps.reporting.odoo_export import export_contacts_csv

        if not is_feature_enabled("FEATURE_ODOO_EXPORT"):
            raise Forbidden("Odoo export is disabled (FEATURE_ODOO_EXPORT=0).")
        resp = HttpResponse(export_contacts_csv(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="dharti_odoo_contacts.csv"'
        resp["X-Odoo-Import-Status"] = "unverified-against-live-odoo"
        return resp


class OdooInvoicesExportView(APIView):
    """F4 read-only Odoo account.move CSV export (gated by FEATURE_ODOO_EXPORT)."""

    permission_classes = Staff

    @extend_schema(responses={(200, "text/csv"): OpenApiTypes.STR})
    def get(self, request):
        from apps.accounts.features import is_feature_enabled
        from apps.common.errors import Forbidden
        from apps.reporting.odoo_export import export_invoices_csv

        if not is_feature_enabled("FEATURE_ODOO_EXPORT"):
            raise Forbidden("Odoo export is disabled (FEATURE_ODOO_EXPORT=0).")
        resp = HttpResponse(export_invoices_csv(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="dharti_odoo_invoices.csv"'
        resp["X-Odoo-Import-Status"] = "unverified-against-live-odoo"
        return resp
