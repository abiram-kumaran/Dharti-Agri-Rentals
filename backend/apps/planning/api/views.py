"""Planning API views: F3 Season Capacity Planner (gated by FEATURE_CAPACITY_PLANNER)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.features import is_feature_enabled
from apps.common.audit import audit
from apps.common.errors import Forbidden, NotFound, ValidationFailed
from apps.common.permissions import HasRole
from apps.planning.capacity import village_batching_suggestions, weekly_capacity_plan
from apps.planning.models import OperationWindow

Staff = [IsAuthenticated, HasRole("OWNER", "MANAGER")]


def _require_capacity_flag() -> None:
    if not is_feature_enabled("FEATURE_CAPACITY_PLANNER"):
        raise Forbidden("Season capacity planner is disabled (FEATURE_CAPACITY_PLANNER=0).")


def _parse_iso_date(raw: str | None, field: str, default: date) -> date:
    if not raw:
        return default
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ValidationFailed(fields={field: ["Enter a valid date (YYYY-MM-DD)."]}) from exc


class CapacityPlanView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        _require_capacity_flag()
        today = timezone.localdate()
        date_from = _parse_iso_date(request.query_params.get("from"), "from", today)
        date_to = _parse_iso_date(
            request.query_params.get("to"), "to", date_from + timedelta(weeks=8)
        )
        if date_to < date_from:
            raise ValidationFailed(fields={"to": ["End date must be on or after start date."]})
        if (date_to - date_from).days > 370:
            raise ValidationFailed(fields={"to": ["Date range cannot exceed 370 days."]})
        machine_type = (request.query_params.get("machine_type") or "").strip() or None
        return Response(
            weekly_capacity_plan(date_from=date_from, date_to=date_to, machine_type=machine_type)
        )


class BatchingSuggestionsView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        _require_capacity_flag()
        today = timezone.localdate()
        date_from = _parse_iso_date(request.query_params.get("from"), "from", today)
        date_to = _parse_iso_date(
            request.query_params.get("to"), "to", date_from + timedelta(days=30)
        )
        return Response(village_batching_suggestions(date_from=date_from, date_to=date_to))


class OperationWindowListView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        _require_capacity_flag()
        rows = [
            {
                "id": w.pk,
                "crop": w.crop,
                "operation": w.operation,
                "machine_type": w.machine_type,
                "start_week": w.start_week,
                "end_week": w.end_week,
                "hours_per_acre": str(w.hours_per_acre),
                "is_placeholder": w.is_placeholder,
                "notes": w.notes,
            }
            for w in OperationWindow.objects.all().order_by("machine_type", "start_week", "crop")
        ]
        return Response({"results": rows})


class OperationWindowDetailView(APIView):
    permission_classes = [IsAuthenticated, HasRole("OWNER")]

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request, pk: int):
        _require_capacity_flag()
        w = OperationWindow.objects.filter(pk=pk).first()
        if w is None:
            raise NotFound("Operation window not found.")
        before = {
            "start_week": w.start_week,
            "end_week": w.end_week,
            "hours_per_acre": str(w.hours_per_acre),
            "is_placeholder": w.is_placeholder,
        }
        data = request.data if isinstance(request.data, dict) else {}
        if "start_week" in data:
            sw = int(data["start_week"])
            if not (1 <= sw <= 53):
                raise ValidationFailed(fields={"start_week": ["Must be between 1 and 53."]})
            w.start_week = sw
        if "end_week" in data:
            ew = int(data["end_week"])
            if not (1 <= ew <= 53):
                raise ValidationFailed(fields={"end_week": ["Must be between 1 and 53."]})
            w.end_week = ew
        if "hours_per_acre" in data:
            try:
                hpa = Decimal(str(data["hours_per_acre"]))
            except InvalidOperation as exc:
                raise ValidationFailed(
                    fields={"hours_per_acre": ["Enter a valid number."]}
                ) from exc
            if hpa <= 0:
                raise ValidationFailed(fields={"hours_per_acre": ["Must be greater than 0."]})
            w.hours_per_acre = hpa
        if "is_placeholder" in data:
            w.is_placeholder = bool(data["is_placeholder"])
        if "notes" in data:
            w.notes = str(data["notes"])
        w.save()
        audit(
            request.user,
            "operation_window",
            w.pk,
            "UPDATE",
            before=before,
            after={
                "start_week": w.start_week,
                "end_week": w.end_week,
                "hours_per_acre": str(w.hours_per_acre),
                "is_placeholder": w.is_placeholder,
            },
        )
        return Response(
            {
                "id": w.pk,
                "crop": w.crop,
                "operation": w.operation,
                "machine_type": w.machine_type,
                "start_week": w.start_week,
                "end_week": w.end_week,
                "hours_per_acre": str(w.hours_per_acre),
                "is_placeholder": w.is_placeholder,
                "notes": w.notes,
            }
        )


def _require_replan_flag() -> None:
    if not is_feature_enabled("FEATURE_REPLAN"):
        raise Forbidden("Re-plan tool is disabled (FEATURE_REPLAN=0).")


def _serialize_proposal(p) -> dict:
    d = p.disruption
    return {
        "id": p.pk,
        "status": p.status,
        "disruption": {
            "id": d.pk,
            "disruption_type": d.disruption_type,
            "village_id": d.village_id,
            "machine_id": d.machine_id,
            "window_start": d.window_start.isoformat(),
            "window_end": d.window_end.isoformat(),
            "reason": d.reason,
            "status": d.status,
        },
        "summary": p.summary,
        "diff": p.diff,
        "created_at": p.created_at.isoformat(),
        "applied_at": p.applied_at.isoformat() if p.applied_at else None,
    }


class ReplanProposeView(APIView):
    permission_classes = Staff

    @extend_schema(request=OpenApiTypes.OBJECT, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        _require_replan_flag()
        from apps.planning import replan

        data = request.data if isinstance(request.data, dict) else {}
        proposal = replan.propose(
            disruption_type=data.get("disruption_type", ""),
            window_start=data.get("window_start"),
            window_end=data.get("window_end"),
            reason=data.get("reason", ""),
            village_id=data.get("village_id") or None,
            machine_id=data.get("machine_id") or None,
            actor=request.user,
        )
        return Response(_serialize_proposal(proposal), status=201)


class ReplanProposalListView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        _require_replan_flag()
        from apps.planning.models import ReplanProposal

        rows = ReplanProposal.objects.select_related("disruption").order_by("-created_at")[:50]
        return Response({"results": [_serialize_proposal(p) for p in rows]})


class ReplanApplyView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk: int):
        _require_replan_flag()
        from apps.planning import replan

        proposal = replan.apply(pk, actor=request.user)
        return Response(_serialize_proposal(proposal))
