"""Messages (outbox) API: list, manual mark-sent (wa.me), retry."""

from __future__ import annotations

from apps.common.errors import NotFound, ValidationFailed
from apps.common.pagination import DefaultPagination
from apps.common.permissions import HasRole
from apps.notifications import selectors, services
from apps.notifications.api.serializers import MarkSentSerializer, outbox_payload
from apps.notifications.models import Outbox
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

Staff = [IsAuthenticated, HasRole("OWNER", "MANAGER")]


class OutboxListView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        params = request.query_params
        status = params.get("status")
        if status and status not in Outbox.Status.values:
            raise ValidationFailed(fields={"status": ["Invalid outbox status."]})
        qs = selectors.list_outbox(
            status=status,
            template_code=params.get("template_code") or None,
            phone=params.get("phone") or None,
        )
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([outbox_payload(row) for row in page])


class OutboxMarkSentView(APIView):
    permission_classes = Staff

    @extend_schema(request=MarkSentSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        serializer = MarkSentSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        row = services.mark_outbox_sent(pk, actor=request.user)
        fresh = selectors.get_outbox(row.pk)
        return Response(outbox_payload(fresh))


class OutboxRetryView(APIView):
    permission_classes = Staff

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        row = services.retry_outbox(pk, actor=request.user)
        fresh = selectors.get_outbox(row.pk)
        return Response(outbox_payload(fresh))


def _mechanic_alert_payload(row: Outbox, *, acked: bool = False, acked_at=None) -> dict:
    return {
        "message_id": row.pk,
        "template_code": row.template_code,
        "payload": row.payload,
        "rendered_text": row.rendered_text,
        # Per-user read status (independent across logins) while exposing delivery_status too.
        "status": Outbox.Status.SENT if acked else Outbox.Status.PENDING,
        "acknowledged": acked,
        "acknowledged_at": acked_at.isoformat() if acked_at else None,
        "delivery_status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
    }


class MechanicNotificationsView(APIView):
    """Role-based notification inbox for OWNER, MANAGER, MECHANIC, and OPERATOR."""

    permission_classes = [IsAuthenticated, HasRole("OWNER", "MANAGER", "MECHANIC", "OPERATOR")]
    allow_restricted_user = True

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        from apps.notifications.models import NotificationReceipt

        status = request.query_params.get("status")
        if status and status not in Outbox.Status.values:
            raise ValidationFailed(fields={"status": ["Invalid status."]})
        qs = selectors.list_notifications_for_user(user=request.user, status=status)
        unread_count = selectors.list_notifications_for_user(
            user=request.user, status=Outbox.Status.PENDING
        ).count()
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        page_ids = [r.pk for r in page]
        receipts = {
            rec.outbox_id: rec.acknowledged_at
            for rec in NotificationReceipt.objects.filter(user=request.user, outbox_id__in=page_ids)
        }
        resp = paginator.get_paginated_response(
            [
                _mechanic_alert_payload(r, acked=r.pk in receipts, acked_at=receipts.get(r.pk))
                for r in page
            ]
        )
        resp.data["unread_count"] = unread_count
        return resp


class MechanicNotificationAckView(APIView):
    """Acknowledge one notification independently for the calling user only."""

    permission_classes = [IsAuthenticated, HasRole("OWNER", "MANAGER", "MECHANIC", "OPERATOR")]
    allow_restricted_user = True

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk: int):
        row = selectors.list_notifications_for_user(user=request.user).filter(pk=pk).first()
        if row is None:
            raise NotFound("Notification not found.")
        row, receipt = services.acknowledge_notification(user=request.user, outbox=row)
        return Response(_mechanic_alert_payload(row, acked=True, acked_at=receipt.acknowledged_at))
