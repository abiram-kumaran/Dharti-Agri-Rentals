"""Scheduling API views: intake, bookings, queue, schedule, assignments, weather."""

from __future__ import annotations

from datetime import timedelta

from apps.common.errors import NotFound, ValidationFailed
from apps.common.pagination import DefaultPagination
from apps.common.permissions import HasRole
from apps.scheduling import selectors, services
from apps.scheduling.api.serializers import (
    AssignmentCancelSerializer,
    AssignmentCreateSerializer,
    BookingCancelSerializer,
    BookingCreateSerializer,
    BookingUpdateSerializer,
    GroupBookingSerializer,
    IntakeCreateSerializer,
    IntakeSerializer,
    PrioritySerializer,
    RerunSerializer,
    WeatherHoldSerializer,
    assignment_payload,
    booking_result_payload,
    booking_summary,
    priority_override_payload,
)
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

Staff = [IsAuthenticated, HasRole("OWNER", "MANAGER")]


def _dt(value, field: str):
    parsed = parse_datetime(str(value)) if value not in (None, "") else None
    if parsed is None:
        raise ValidationFailed(fields={field: ["Enter an ISO-8601 datetime."]})
    return parsed


def _booking_from_data(request, data: dict) -> dict:
    payload = dict(data)
    if payload.get("new_field") and "village_id" in payload["new_field"]:
        payload["new_field"] = dict(payload["new_field"])
    return payload


# --------------------------------------------------------------------------- intake


class IntakeListCreateView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: IntakeSerializer(many=True)})
    def get(self, request):
        qs = selectors.list_intake(status=request.query_params.get("status"))
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(IntakeSerializer(page, many=True).data)

    @extend_schema(request=IntakeCreateSerializer, responses={201: IntakeSerializer})
    def post(self, request):
        serializer = IntakeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        intake = services.create_intake(
            channel=data["channel"],
            phone=data["phone"],
            note=data.get("note", ""),
            audio_ref=data.get("audio_ref"),
            received_at=data.get("received_at"),
            actor=request.user,
        )
        return Response(IntakeSerializer(intake).data, status=201)


class IntakeConvertView(APIView):
    permission_classes = Staff

    @extend_schema(request=BookingCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        intake = selectors.get_intake(pk)
        if intake is None:
            raise NotFound("Intake not found.")
        serializer = BookingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        service_type = data.pop("service_type")
        window_start = data.pop("window_start")
        window_end = data.pop("window_end")
        result = services.convert_intake(
            intake,
            service_type=service_type,
            window_start=window_start,
            window_end=window_end,
            actor=request.user,
            **data,
        )
        return Response(booking_result_payload(result), status=201)


class IntakeCloseView(APIView):
    permission_classes = Staff

    @extend_schema(request=None, responses={200: IntakeSerializer})
    def post(self, request, pk):
        intake = selectors.get_intake(pk)
        if intake is None:
            raise NotFound("Intake not found.")
        intake = services.close_intake(intake, actor=request.user)
        return Response(IntakeSerializer(intake).data)


# --------------------------------------------------------------------------- bookings


class BookingListCreateView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        params = request.query_params
        date_from = _dt(params.get("from"), "from") if params.get("from") else None
        date_to = _dt(params.get("to"), "to") if params.get("to") else None
        farmer_id = int(params["farmer_id"]) if params.get("farmer_id") else None
        qs = selectors.list_bookings(
            status=params.get("status"),
            service=params.get("service"),
            farmer_id=farmer_id,
            date_from=date_from,
            date_to=date_to,
        )
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([booking_summary(b) for b in page])

    @extend_schema(request=BookingCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = BookingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = _booking_from_data(request, dict(serializer.validated_data))
        result = services.create_booking(actor=request.user, **data)
        return Response(booking_result_payload(result), status=201)


class BookingDetailView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk):
        booking = selectors.get_booking(pk)
        if booking is None:
            raise NotFound("Booking not found.")
        active = selectors.active_assignments_for_booking(booking)
        return Response(
            {
                "booking": booking_summary(booking),
                "assignments": [assignment_payload(a) for a in active],
            }
        )

    @extend_schema(request=BookingUpdateSerializer, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request, pk):
        serializer = BookingUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        version = data.pop("version")
        booking = services.update_booking(pk, expected_version=version, actor=request.user, **data)
        return Response(booking_summary(selectors.get_booking(booking.pk)))


class BookingCancelView(APIView):
    permission_classes = Staff

    @extend_schema(request=BookingCancelSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        serializer = BookingCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        booking = services.cancel_booking(
            pk, reason=serializer.validated_data.get("reason", ""), actor=request.user
        )
        return Response(booking_summary(selectors.get_booking(booking.pk)))


class BookingDeclineView(APIView):
    permission_classes = Staff

    @extend_schema(request=BookingCancelSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        serializer = BookingCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.get("reason") or "DECLINED"
        booking = services.decline_booking(pk, reason=reason, actor=request.user)
        return Response(booking_summary(selectors.get_booking(booking.pk)))


class BookingPriorityView(APIView):
    permission_classes = Staff

    @extend_schema(request=PrioritySerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        serializer = PrioritySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        from apps.accounts.features import is_feature_enabled
        from apps.scheduling.fairness import override_with_fairness_log

        if is_feature_enabled("FEATURE_FAIRNESS_LEDGER"):
            override_with_fairness_log(
                pk,
                to_tier=serializer.validated_data["to_tier"],
                reason=serializer.validated_data["reason"],
                actor=request.user,
            )
            from apps.scheduling.models import PriorityOverride

            override = (
                PriorityOverride.objects.select_related("booking__farmer", "approved_by")
                .filter(booking_id=pk)
                .order_by("-id")
                .first()
            )
            return Response(priority_override_payload(override), status=201)

        override = services.set_priority(
            pk,
            to_tier=serializer.validated_data["to_tier"],
            reason=serializer.validated_data["reason"],
            actor=request.user,
        )
        override = override.__class__.objects.select_related("booking__farmer", "approved_by").get(
            pk=override.pk
        )
        return Response(priority_override_payload(override), status=201)


class BookingGroupCreateView(APIView):
    permission_classes = Staff

    @extend_schema(request=GroupBookingSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = GroupBookingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        result = services.create_group_booking(actor=request.user, **data)
        return Response(
            {
                "parent": booking_summary(result["parent"]),
                "children": [booking_result_payload(r) for r in result["children"]],
                "confirmed": result["confirmed"],
                "waitlisted": result["waitlisted"],
            },
            status=201,
        )


# --------------------------------------------------------------------------- queue


class QueueView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        limit_raw = request.query_params.get("limit")
        limit = None
        if limit_raw:
            try:
                limit = max(1, min(int(limit_raw), 200))
            except ValueError:
                raise ValidationFailed(fields={"limit": ["Enter a whole number."]}) from None
        rows = selectors.queue(service=request.query_params.get("service"), limit=limit)
        return Response({"count": len(rows), "results": rows})


class QueueLogView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        limit_raw = request.query_params.get("limit", "50")
        try:
            limit = max(1, min(int(limit_raw), 200))
        except ValueError:
            raise ValidationFailed(fields={"limit": ["Enter a whole number."]}) from None
        rows = selectors.queue_log(limit=limit)
        return Response({"count": len(rows), "results": rows})


# --------------------------------------------------------------------------- schedule


class ScheduleView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        params = request.query_params
        # Default to current week if no dates provided
        if not params.get("from") or not params.get("to"):
            now = timezone.now()
            # Start of current week (Monday)
            start_of_week = now - timedelta(days=now.weekday())
            from_dt = start_of_week.replace(hour=0, minute=0, second=0, microsecond=0)
            to_dt = from_dt + timedelta(days=7)
        else:
            from_dt = _dt(params.get("from"), "from")
            to_dt = _dt(params.get("to"), "to")
        if to_dt <= from_dt:
            raise ValidationFailed(fields={"to": ["Range end must be after start."]})
        machine_id = None
        operator_id = None
        resource = params.get("resource")
        resource_id = params.get("resource_id")
        if resource_id:
            try:
                rid = int(resource_id)
            except ValueError:
                raise ValidationFailed(fields={"resource_id": ["Enter a whole number."]}) from None
            if resource == "operator":
                operator_id = rid
            else:
                machine_id = rid
        return Response(
            selectors.schedule_board(
                from_dt=from_dt, to_dt=to_dt, machine_id=machine_id, operator_id=operator_id
            )
        )


class AvailabilityView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        params = request.query_params
        if not params.get("service"):
            raise ValidationFailed(fields={"service": ["service is required."]})
        if not params.get("from") or not params.get("to"):
            raise ValidationFailed(fields={"from": ["from and to are required."]})
        duration = None
        if params.get("duration"):
            try:
                duration = float(params["duration"])
            except ValueError:
                raise ValidationFailed(fields={"duration": ["Enter hours, e.g. 2.5."]}) from None
        # Support both ?village=N and ?village_id=N
        village = params.get("village") or params.get("village_id")
        if village and not str(village).isdigit():
            from apps.farmers.models import Village

            match = Village.objects.filter(name__iexact=village).first()
            if match is None:
                raise ValidationFailed(fields={"village": ["Unknown village."]})
            village = match.pk
        result = services.availability(
            service=params["service"],
            from_dt=_dt(params.get("from"), "from"),
            to_dt=_dt(params.get("to"), "to"),
            village=village if village else None,
            duration_hours=duration,
        )
        return Response(result)


class AssignmentCreateView(APIView):
    permission_classes = Staff

    @extend_schema(request=AssignmentCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = AssignmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        assignment = services.confirm_assignment(
            booking=data["booking_id"],
            machine=data["machine_id"],
            implement=data.get("implement_id"),
            operator=data.get("operator_id"),
            work_start=data["work_start"],
            work_end=data["work_end"],
            actor=request.user,
            manual=True,
        )
        assignment = selectors.get_assignment(assignment.pk)
        return Response(assignment_payload(assignment), status=201)


class AssignmentCancelView(APIView):
    permission_classes = Staff

    @extend_schema(request=AssignmentCancelSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        serializer = AssignmentCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        assignment = services.cancel_assignment(
            pk,
            reason=serializer.validated_data.get("reason") or "CANCELLED_BY_STAFF",
            actor=request.user,
        )
        assignment = selectors.get_assignment(assignment.pk)
        return Response(assignment_payload(assignment))


class WeatherHoldView(APIView):
    permission_classes = Staff

    @extend_schema(request=WeatherHoldSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = WeatherHoldSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = services.apply_weather_hold(
            date_from=data["date_from"],
            date_to=data["date_to"],
            reason=data["reason"],
            village_ids=data.get("village_ids") or None,
            actor=request.user,
        )
        return Response(result, status=201)


class RerunView(APIView):
    permission_classes = Staff

    @extend_schema(request=RerunSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = RerunSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = services.run_allocator(
            service_type=data.get("service_type"),
            from_date=data.get("from_date"),
            actor=request.user,
        )
        return Response(result)
