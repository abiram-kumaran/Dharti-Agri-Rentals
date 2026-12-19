"""Farmer, village, unit-conversion and group endpoints. Views parse → one service → shape."""

from __future__ import annotations

from apps.catalog import selectors as catalog_selectors
from apps.catalog import services as catalog_services
from apps.common.errors import NotFound, ValidationFailed
from apps.common.pagination import DefaultPagination
from apps.common.permissions import HasRole
from apps.farmers import selectors, services
from apps.farmers.api.serializers import (
    FarmerCreateSerializer,
    FarmerGroupSerializer,
    FarmerListSerializer,
    FarmerSerializer,
    FarmerUpdateSerializer,
    FieldCreateSerializer,
    FieldSerializer,
    GroupCreateSerializer,
    GroupMemberAddSerializer,
    GroupRateSerializer,
    GroupRatesPutSerializer,
    StatementEntrySerializer,
    UnitConvertQuerySerializer,
    VillageBighaSerializer,
    VillageSerializer,
)
from apps.farmers.models import FarmerGroup, Village
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

Staff = [IsAuthenticated, HasRole("OWNER", "MANAGER")]


class FarmerListCreateView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: FarmerListSerializer(many=True)})
    def get(self, request):
        qs = selectors.list_farmers(search=request.query_params.get("search"))
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(FarmerListSerializer(page, many=True).data)

    @extend_schema(request=FarmerCreateSerializer, responses={201: FarmerSerializer})
    def post(self, request):
        serializer = FarmerCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        farmer = services.create_farmer(
            name=data["name"],
            phone=data["phone"],
            village=data["village_id"],
            language=data.get("language", "hi"),
            actor=request.user,
        )
        farmer = selectors.get_farmer(farmer.pk)
        return Response(FarmerSerializer(farmer).data, status=201)


class FarmerDetailView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: FarmerSerializer})
    def get(self, request, pk):
        farmer = selectors.get_farmer(pk)
        if farmer is None:
            raise NotFound("Farmer not found.")
        return Response(FarmerSerializer(farmer).data)

    @extend_schema(request=FarmerUpdateSerializer, responses={200: FarmerSerializer})
    def patch(self, request, pk):
        farmer = selectors.get_farmer(pk)
        if farmer is None:
            raise NotFound("Farmer not found.")
        serializer = FarmerUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        if "village_id" in data:
            data["village"] = data.pop("village_id")
        farmer = services.update_farmer(farmer, actor=request.user, **data)
        farmer = selectors.get_farmer(farmer.pk)
        return Response(FarmerSerializer(farmer).data)


class FarmerLookupView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: FarmerSerializer})
    def get(self, request):
        phone = (request.query_params.get("phone") or "").strip()
        if not phone:
            raise ValidationFailed(fields={"phone": ["Provide ?phone= to look up a farmer."]})
        farmer = selectors.farmer_by_phone(phone)
        if farmer is None:
            raise NotFound("No farmer found with that phone.")
        farmer = selectors.get_farmer(farmer.pk)
        return Response(FarmerSerializer(farmer).data)


class FarmerFieldsView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: FieldSerializer(many=True)})
    def get(self, request, pk):
        farmer = selectors.get_farmer(pk)
        if farmer is None:
            raise NotFound("Farmer not found.")
        return Response(FieldSerializer(selectors.list_fields(farmer), many=True).data)

    @extend_schema(request=FieldCreateSerializer, responses={201: FieldSerializer})
    def post(self, request, pk):
        farmer = selectors.get_farmer(pk)
        if farmer is None:
            raise NotFound("Farmer not found.")
        serializer = FieldCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        field = services.create_field(
            farmer=farmer,
            label=data["label"],
            value=data["value"],
            unit=data["unit"],
            village=data.get("village_id"),
            lat=data.get("lat"),
            lng=data.get("lng"),
            actor=request.user,
        )
        field = farmer.fields.select_related("village").filter(pk=field.pk).first()
        return Response(FieldSerializer(field).data, status=201)


class FarmerStatementView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: dict})
    def get(self, request, pk):
        farmer = selectors.get_farmer(pk)
        if farmer is None:
            raise NotFound("Farmer not found.")
        statement = selectors.farmer_statement(farmer)
        return Response(
            {
                "farmer": {"id": farmer.pk, "name": farmer.name, "phone": farmer.phone},
                "balances": {k: str(v) for k, v in statement["balances"].items()},
                "entries": StatementEntrySerializer(statement["entries"], many=True).data,
            }
        )


class VillageListView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: VillageSerializer(many=True)})
    def get(self, request):
        return Response(VillageSerializer(selectors.list_villages(), many=True).data)


class VillageDetailView(APIView):
    permission_classes = Staff

    @extend_schema(request=VillageBighaSerializer, responses={200: VillageSerializer})
    def patch(self, request, pk):
        village = selectors.get_village(pk)
        if village is None:
            raise NotFound("Village not found.")
        serializer = VillageBighaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        village = services.update_village_bigha(
            village,
            bigha_acres=serializer.validated_data["bigha_acres"],
            actor=request.user,
        )
        return Response(VillageSerializer(village).data)


class UnitsConvertView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: dict})
    def get(self, request):
        serializer = UnitConvertQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        village = None
        if data.get("village") is not None:
            village = selectors.get_village(data["village"])
            if village is None:
                raise NotFound("Village not found.")
        else:
            district = data.get("district") or "Indore"
            village = Village(name="", district=district)
        conv = services.convert(data["value"], data["unit"], village)
        return Response(
            {
                "value": str(conv.value),
                "unit": conv.unit,
                "factor": str(conv.factor),
                "acres": str(conv.acres),
                "source": conv.source,
                "village": village.name or None,
                "district": village.district,
            }
        )


class GroupListCreateView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: FarmerGroupSerializer(many=True)})
    def get(self, request):
        return Response(FarmerGroupSerializer(selectors.list_groups(), many=True).data)

    @extend_schema(request=GroupCreateSerializer, responses={201: FarmerGroupSerializer})
    def post(self, request):
        serializer = GroupCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        leader = None
        if data.get("leader_id"):
            leader = selectors.get_farmer(data["leader_id"])
            if leader is None:
                raise ValidationFailed(fields={"leader_id": ["Farmer not found."]})
        village = None
        if data.get("village_id"):
            village = selectors.get_village(data["village_id"])
            if village is None:
                raise ValidationFailed(fields={"village_id": ["Village not found."]})
        group = services.create_group(
            name=data["name"], leader=leader, village=village, actor=request.user
        )
        group = selectors.list_groups().filter(pk=group.pk).first()
        return Response(FarmerGroupSerializer(group).data, status=201)


class GroupMembersView(APIView):
    permission_classes = Staff

    @extend_schema(request=GroupMemberAddSerializer, responses={201: dict})
    def post(self, request, pk):
        group = FarmerGroup.objects.filter(pk=pk).first()
        if group is None:
            raise NotFound("Group not found.")
        serializer = GroupMemberAddSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        farmer = selectors.get_farmer(serializer.validated_data["farmer_id"])
        if farmer is None:
            raise ValidationFailed(fields={"farmer_id": ["Farmer not found."]})
        member = services.add_group_member(group, farmer)
        return Response({"id": member.pk, "group": group.pk, "farmer": farmer.pk}, status=201)


class GroupRatesView(APIView):
    permission_classes = Staff

    @extend_schema(methods=["PUT"], request=GroupRatesPutSerializer, responses={200: dict})
    def put(self, request, pk):
        group = FarmerGroup.objects.filter(pk=pk).first()
        if group is None:
            raise NotFound("Group not found.")
        serializer = GroupRatesPutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            saved = catalog_services.set_group_rates(
                group, serializer.validated_data["rates"], actor=request.user
            )
        return Response(
            {
                "group": group.pk,
                "rates": GroupRateSerializer(saved, many=True).data,
                "all_rates": GroupRateSerializer(
                    catalog_selectors.group_rates(group.pk), many=True
                ).data,
            }
        )
