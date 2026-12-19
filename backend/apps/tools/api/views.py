"""Tools API views: inventory, checkout, return and the overdue board."""

from __future__ import annotations

from apps.common.errors import NotFound, ValidationFailed
from apps.common.pagination import DefaultPagination
from apps.common.permissions import HasRole
from apps.tools import selectors, services
from apps.tools.api.serializers import (
    ToolCheckoutCreateSerializer,
    ToolReturnSerializer,
    checkout_payload,
    tool_payload,
)
from apps.tools.models import ToolItem
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

Staff = [IsAuthenticated, HasRole("OWNER", "MANAGER")]
ReadRoles = [IsAuthenticated, HasRole("OWNER", "MANAGER", "MECHANIC")]


class ToolListView(APIView):
    permission_classes = ReadRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        status = request.query_params.get("status")
        tool_type = request.query_params.get("tool_type")
        if status and status not in ToolItem.Status.values:
            raise ValidationFailed(fields={"status": ["Invalid tool status."]})
        if tool_type and tool_type not in ToolItem.ToolType.values:
            raise ValidationFailed(fields={"tool_type": ["Invalid tool type."]})
        qs = selectors.list_tools(status=status, tool_type=tool_type)
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([tool_payload(t) for t in page])


class ToolCheckoutCreateView(APIView):
    permission_classes = Staff

    @extend_schema(request=ToolCheckoutCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        tool = selectors.get_tool(pk)
        if tool is None:
            raise NotFound("Tool not found.")
        serializer = ToolCheckoutCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        farmer_id = data.pop("farmer_id")
        days = data.pop("days", None)
        _ = days
        checkout = services.checkout_tool(
            tool=tool,
            farmer=farmer_id,
            actor=request.user,
            **data,
        )
        refreshed = selectors.get_checkout(checkout.pk)
        return Response(checkout_payload(refreshed or checkout), status=201)


class ToolCheckoutReturnView(APIView):
    permission_classes = Staff

    @extend_schema(request=ToolReturnSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        checkout = selectors.get_checkout(pk)
        if checkout is None:
            raise NotFound("Tool checkout not found.")
        serializer = ToolReturnSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        services.return_tool(
            checkout=checkout,
            actor=request.user,
            **serializer.validated_data,
        )
        refreshed = selectors.get_checkout(pk)
        return Response(checkout_payload(refreshed or checkout))


class ToolCheckoutListView(APIView):
    permission_classes = ReadRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        params = request.query_params
        overdue = str(params.get("overdue", "")).lower() in {"true", "1", "yes"}
        qs = selectors.list_checkouts(
            overdue=overdue,
            farmer_id=int(params["farmer_id"]) if params.get("farmer_id") else None,
            tool_id=int(params["tool_id"]) if params.get("tool_id") else None,
        )
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([checkout_payload(c) for c in page])


class OverdueBoardView(APIView):
    permission_classes = ReadRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        return Response({"overdue": selectors.overdue_board()})
