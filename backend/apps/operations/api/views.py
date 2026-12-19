"""Operations API views: jobs, operator assignments, idle, fuel logs.

Every view parses the request and calls ONE service/selector, then shapes the response.
"""

from __future__ import annotations

from apps.billing.services import get_invoice_for_job
from apps.catalog.models import Operator
from apps.common.errors import Forbidden, NotFound, ValidationFailed
from apps.common.pagination import DefaultPagination
from apps.common.permissions import HasRole
from apps.operations import selectors, services
from apps.operations.api.serializers import (
    ConfirmSerializer,
    DisputeSerializer,
    FuelCreateSerializer,
    IdleCreateSerializer,
    JobFinishSerializer,
    JobStartSerializer,
    ResolveSerializer,
    assignment_payload,
    fuel_payload,
    idle_event_payload,
    invoice_payload,
    job_payload,
)
from apps.operations.models import Job
from django.utils.dateparse import parse_date
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

Staff = [IsAuthenticated, HasRole("OWNER", "MANAGER")]
OperatorOrStaff = [IsAuthenticated, HasRole("OWNER", "MANAGER", "OPERATOR")]
FuelRoles = [IsAuthenticated, HasRole("OWNER", "MANAGER", "OPERATOR", "MECHANIC")]


def _job_or_404(pk) -> Job:
    job = selectors.get_job(pk)
    if job is None:
        raise NotFound("Job not found.")
    return job


def _check_job_access(user, job: Job) -> None:
    role = getattr(user, "role", None)
    if role in {"OWNER", "MANAGER"}:
        return
    if role != "OPERATOR":
        raise Forbidden()
    operator = job.assignment.operator
    if operator is None or operator.user_id != user.pk:
        raise Forbidden("Operators can only access their own jobs.")


def _confirmed_response(job: Job) -> dict:
    invoice = getattr(job, "_invoice", None) or get_invoice_for_job(job)
    return {"job": job_payload(job), "invoice": invoice_payload(invoice)}


class JobListView(APIView):
    permission_classes = OperatorOrStaff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        status = request.query_params.get("status")
        if status and status not in Job.Status.values:
            raise ValidationFailed(fields={"status": ["Invalid job status."]})
        operator_user = request.user if request.user.role == "OPERATOR" else None
        assignment_id = request.query_params.get("assignment_id")
        qs = selectors.list_jobs(
            status=status,
            operator_user=operator_user,
            assignment_id=int(assignment_id) if assignment_id else None,
        )
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([job_payload(j) for j in page])


class JobDetailView(APIView):
    permission_classes = OperatorOrStaff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk):
        job = _job_or_404(pk)
        _check_job_access(request.user, job)
        return Response(job_payload(job))


class JobStartView(APIView):
    permission_classes = OperatorOrStaff

    @extend_schema(request=JobStartSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = JobStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        assignment_id = data.pop("assignment_id")
        job = services.start_job(
            assignment=assignment_id,
            actor=request.user,
            **data,
        )
        return Response(job_payload(job), status=201)


class JobIdleView(APIView):
    permission_classes = OperatorOrStaff

    @extend_schema(request=IdleCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        job = _job_or_404(pk)
        serializer = IdleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        event = services.record_idle(job=job, actor=request.user, **serializer.validated_data)
        return Response(idle_event_payload(event), status=201)


class JobFuelView(APIView):
    permission_classes = FuelRoles

    @extend_schema(request=FuelCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        job = _job_or_404(pk)
        serializer = FuelCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        job_id = data.pop("job_id", None)
        if job_id is not None and int(job_id) != job.pk:
            raise ValidationFailed(fields={"job_id": ["Must match the job in the URL."]})
        machine_id = data.pop("machine_id", None)
        log = services.record_fuel(
            machine=machine_id,
            job=job,
            actor=request.user,
            **data,
        )
        return Response(fuel_payload(log), status=201)


class JobFinishView(APIView):
    permission_classes = OperatorOrStaff

    @extend_schema(request=JobFinishSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        job = _job_or_404(pk)
        serializer = JobFinishSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        job = services.finish_job(job=job, actor=request.user, **data)
        return Response(job_payload(job))


class JobRequestOTPView(APIView):
    permission_classes = OperatorOrStaff

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        job = _job_or_404(pk)
        job = services.request_otp(job, actor=request.user)
        return Response(job_payload(job))


class JobConfirmView(APIView):
    permission_classes = OperatorOrStaff

    @extend_schema(request=ConfirmSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        job = _job_or_404(pk)
        serializer = ConfirmSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        job = services.confirm_job(
            job=job,
            method=data["method"],
            otp=data.get("otp"),
            reason=data.get("reason"),
            actor=request.user,
        )
        return Response(_confirmed_response(job))


class JobDisputeView(APIView):
    permission_classes = OperatorOrStaff

    @extend_schema(request=DisputeSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        job = _job_or_404(pk)
        serializer = DisputeSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        note = data.get("reason") or data.get("dispute_note") or ""
        job = services.dispute_job(job=job, reason=note, actor=request.user)
        return Response(job_payload(job))


class JobResolveView(APIView):
    permission_classes = Staff

    @extend_schema(request=ResolveSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        job = _job_or_404(pk)
        serializer = ResolveSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        job = services.resolve_job(
            job=job,
            reason=data["reason"],
            final_area_acres=data.get("final_area_acres"),
            idle_overrides=data.get("idle_overrides") or [],
            actor=request.user,
        )
        return Response(_confirmed_response(job))


class OperatorMeAssignmentsView(APIView):
    permission_classes = OperatorOrStaff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        role = request.user.role
        operator_user = None
        if role == "OPERATOR":
            operator_user = request.user
        else:
            operator_id = request.query_params.get("operator_id")
            if operator_id:
                op = Operator.objects.select_related("user").filter(pk=operator_id).first()
                if op is None:
                    raise NotFound("Operator not found.")
                operator_user = op.user
            elif hasattr(request.user, "operator_profile"):
                operator_user = request.user
            else:
                raise ValidationFailed(
                    fields={"operator_id": ["Provide operator_id for staff queries."]}
                )
        date_raw = request.query_params.get("date")
        on_date = None
        if date_raw:
            on_date = parse_date(date_raw)
            if on_date is None:
                raise ValidationFailed(fields={"date": ["Use YYYY-MM-DD."]})
        qs = selectors.operator_assignments(operator_user=operator_user, on_date=on_date)
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([assignment_payload(a) for a in page])


class FuelLogListCreateView(APIView):
    permission_classes = FuelRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        params = request.query_params
        qs = selectors.list_fuel_logs(
            machine_id=int(params["machine_id"]) if params.get("machine_id") else None,
            job_id=int(params["job_id"]) if params.get("job_id") else None,
            date_from=parse_date(params["date_from"]) if params.get("date_from") else None,
            date_to=parse_date(params["date_to"]) if params.get("date_to") else None,
        )
        if request.user.role == "OPERATOR":
            qs = qs.filter(filled_by=request.user)
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([fuel_payload(log) for log in page])

    @extend_schema(request=FuelCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = FuelCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        machine_id = data.pop("machine_id", None)
        job_id = data.pop("job_id", None)
        log = services.record_fuel(
            machine=machine_id,
            job=job_id,
            actor=request.user,
            **data,
        )
        return Response(fuel_payload(log), status=201)


class AreaDisputesListView(APIView):
    """F1 Area Ledger disputes list (gated by FEATURE_AREA_LEDGER)."""

    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        from apps.accounts.features import is_feature_enabled
        from apps.common.errors import Forbidden
        from apps.operations.models import Job

        if not is_feature_enabled("FEATURE_AREA_LEDGER"):
            raise Forbidden("Area ledger is disabled (FEATURE_AREA_LEDGER=0).")
        qs = (
            Job.objects.filter(area_dispute=True)
            .select_related(
                "assignment__booking__farmer",
                "assignment__booking__field__village",
                "assignment__booking__service_type",
                "assignment__machine",
                "assignment__implement",
                "assignment__operator",
            )
            .order_by("-created_at")
        )
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([job_payload(j) for j in page])
