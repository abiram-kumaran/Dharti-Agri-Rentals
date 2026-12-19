"""Additive API views for F2 Fairness Ledger (gated by FEATURE_FAIRNESS_LEDGER)."""

from __future__ import annotations

from apps.accounts.features import is_feature_enabled
from apps.common.errors import Forbidden, ValidationFailed
from apps.common.permissions import HasRole
from apps.scheduling import fairness
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

Staff = [IsAuthenticated, HasRole("OWNER", "MANAGER")]


def _require_fairness_flag() -> None:
    if not is_feature_enabled("FEATURE_FAIRNESS_LEDGER"):
        raise Forbidden("Fairness ledger is disabled (FEATURE_FAIRNESS_LEDGER=0).")


class FairnessQueueBoardView(APIView):
    """Public read-only village queue board (first name + village only, zero phone/full name)."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        _require_fairness_flag()
        service = (request.query_params.get("service") or "").strip() or None
        village = (request.query_params.get("village") or "").strip() or None
        return Response(fairness.village_queue_board(service=service, village=village))


class FairnessOverrideListView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        _require_fairness_flag()
        return Response({"results": fairness.list_fairness_overrides()})


class FairnessNotifyPositionsView(APIView):
    permission_classes = Staff

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        _require_fairness_flag()
        data = request.data if isinstance(request.data, dict) else {}
        service = (data.get("service") or "").strip() or None
        return Response(fairness.send_queue_position_notices(service=service, actor=request.user))


class FairnessBookingOverrideView(APIView):
    permission_classes = Staff

    @extend_schema(request=OpenApiTypes.OBJECT, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk: int):
        _require_fairness_flag()
        data = request.data if isinstance(request.data, dict) else {}
        raw_tier = data.get("to_tier")
        try:
            to_tier = int(raw_tier)
        except (TypeError, ValueError) as exc:
            raise ValidationFailed(fields={"to_tier": ["Tier must be 1, 2 or 3."]}) from exc
        reason = str(data.get("reason") or "")
        entry = fairness.override_with_fairness_log(
            pk, to_tier=to_tier, reason=reason, actor=request.user
        )
        return Response(
            {
                "id": entry.pk,
                "token_no": entry.booking_id,
                "previous_position": entry.previous_position,
                "new_position": entry.new_position,
                "reason": entry.reason,
                "created_at": entry.created_at.isoformat(),
            },
            status=201,
        )
