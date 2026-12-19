"""Maintenance API views: due board, service records, breakdowns, parts, subsidy/loans."""

from __future__ import annotations

from apps.common.errors import NotFound, ValidationFailed
from apps.common.pagination import DefaultPagination
from apps.common.permissions import HasRole
from apps.maintenance import selectors, services
from apps.maintenance.api.serializers import (
    BreakdownCreateSerializer,
    BreakdownUpdateSerializer,
    PartCreateSerializer,
    PartUpdateSerializer,
    PartUseSerializer,
    ServiceRecordCreateSerializer,
    SubsidyClaimCreateSerializer,
    breakdown_payload,
    loan_payload,
    part_payload,
    part_usage_payload,
    service_record_payload,
    subsidy_claim_payload,
)
from apps.maintenance.models import Breakdown
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

MaintenanceRoles = [IsAuthenticated, HasRole("OWNER", "MANAGER", "MECHANIC")]
FinanceReadRoles = [IsAuthenticated, HasRole("OWNER", "MANAGER")]
OwnerOnly = [IsAuthenticated, HasRole("OWNER")]


def _paginated(request, rows, payload):
    paginator = DefaultPagination()
    page = paginator.paginate_queryset(rows, request)
    return paginator.get_paginated_response([payload(item) for item in page])


class MaintenanceDueView(APIView):
    permission_classes = MaintenanceRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        status = request.query_params.get("status")
        machine_type = request.query_params.get("machine_type")
        rows = selectors.list_due_machines(status=status, machine_type=machine_type)
        if str(request.query_params.get("due", "")).lower() in {"true", "1", "yes"}:
            rows = [r for r in rows if r["status"] != selectors.OK]
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(rows, request)
        return paginator.get_paginated_response(page)


class ServiceRecordListCreateView(APIView):
    permission_classes = MaintenanceRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        params = request.query_params
        qs = selectors.list_service_records(
            machine_id=int(params["machine_id"]) if params.get("machine_id") else None
        )
        return _paginated(request, qs, service_record_payload)

    @extend_schema(request=ServiceRecordCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = ServiceRecordCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        machine_id = data.pop("machine_id")
        mechanic_id = data.pop("mechanic_id", None)
        record = services.record_service(
            machine_id,
            actor=request.user,
            mechanic=mechanic_id,
            **data,
        )
        return Response(service_record_payload(record), status=201)


class BreakdownListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), HasRole("OWNER", "MANAGER", "MECHANIC", "OPERATOR")()]
        return [IsAuthenticated(), HasRole("OWNER", "MANAGER", "MECHANIC")()]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        status = request.query_params.get("status")
        if status and status not in Breakdown.Status.values:
            raise ValidationFailed(fields={"status": ["Invalid breakdown status."]})
        qs = selectors.list_breakdowns(status=status)
        return _paginated(request, qs, breakdown_payload)

    @extend_schema(request=BreakdownCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = BreakdownCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        breakdown = services.report_breakdown(
            data.pop("machine_id"),
            data.pop("description"),
            actor=request.user,
            job=data.pop("job_id", None),
            required_part=data.pop("required_part_id", None),
            reported_at=data.pop("reported_at", None),
        )
        return Response(breakdown_payload(breakdown), status=201)


class BreakdownDetailView(APIView):
    permission_classes = MaintenanceRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk):
        breakdown = selectors.get_breakdown(pk)
        if breakdown is None:
            raise NotFound("Breakdown not found.")
        return Response(breakdown_payload(breakdown))

    @extend_schema(request=BreakdownUpdateSerializer, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request, pk):
        breakdown = selectors.get_breakdown(pk)
        if breakdown is None:
            raise NotFound("Breakdown not found.")
        serializer = BreakdownUpdateSerializer(data=request.data or {}, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        kwargs: dict = {
            "status": data.get("status"),
            "description": data.get("description"),
            "note": data.get("reason") or data.get("note") or "",
            "actor": request.user,
        }
        if "required_part_id" in data:
            kwargs["required_part"] = data["required_part_id"]
        breakdown = services.update_breakdown(breakdown, **kwargs)
        return Response(breakdown_payload(breakdown))


class PartListCreateView(APIView):
    permission_classes = MaintenanceRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        qs = selectors.list_parts()
        return _paginated(request, qs, part_payload)

    @extend_schema(request=PartCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = PartCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        part = services.create_part(actor=request.user, **serializer.validated_data)
        return Response(part_payload(part), status=201)


class PartDetailView(APIView):
    permission_classes = MaintenanceRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk):
        part = selectors.get_part(pk)
        if part is None:
            raise NotFound("Spare part not found.")
        return Response(part_payload(part))

    @extend_schema(request=PartUpdateSerializer, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request, pk):
        part = selectors.get_part(pk)
        if part is None:
            raise NotFound("Spare part not found.")
        serializer = PartUpdateSerializer(data=request.data or {}, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        if "unit_cost" in data:
            part = services.update_part(
                part, actor=request.user, unit_cost=data.pop("unit_cost"), **data
            )
        else:
            part = services.update_part(part, actor=request.user, **data)
        return Response(part_payload(part))

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        part = selectors.get_part(pk)
        if part is None:
            raise NotFound("Spare part not found.")
        services.delete_part(part, actor=request.user)
        return Response(status=204)


class PartUseView(APIView):
    permission_classes = MaintenanceRoles

    @extend_schema(request=PartUseSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        part = selectors.get_part(pk)
        if part is None:
            raise NotFound("Spare part not found.")
        serializer = PartUseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        usage = services.use_part(
            part,
            data["machine_id"],
            data["qty"],
            breakdown=data.get("breakdown_id"),
            used_on=data.get("used_on"),
            actor=request.user,
        )
        return Response(part_usage_payload(usage), status=201)


class PartLowStockView(APIView):
    permission_classes = MaintenanceRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        qs = selectors.list_parts(low_stock=True)
        return _paginated(request, qs, part_payload)


class SubsidyClaimListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), HasRole("OWNER")()]
        return [IsAuthenticated(), HasRole("OWNER", "MANAGER")()]

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        params = request.query_params
        status = params.get("status")
        qs = selectors.list_subsidy_claims(
            machine_id=int(params["machine_id"]) if params.get("machine_id") else None,
            status=status,
        )
        return _paginated(request, qs, subsidy_claim_payload)

    @extend_schema(request=SubsidyClaimCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = SubsidyClaimCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        claim = services.create_subsidy_claim(data.pop("machine_id"), actor=request.user, **data)
        return Response(subsidy_claim_payload(claim), status=201)


class LoanListView(APIView):
    permission_classes = FinanceReadRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        params = request.query_params
        qs = selectors.list_loans(
            machine_id=int(params["machine_id"]) if params.get("machine_id") else None
        )
        return _paginated(request, qs, loan_payload)
