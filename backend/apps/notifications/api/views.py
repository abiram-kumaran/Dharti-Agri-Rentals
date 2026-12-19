"""Messages (outbox) API: list, manual mark-sent (wa.me), retry."""

from __future__ import annotations

from apps.common.errors import ValidationFailed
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
