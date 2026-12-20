"""Catalog endpoints: service types, machines, operators, operator leave."""

from __future__ import annotations

from apps.accounts.models import User
from apps.catalog import selectors, services
from apps.catalog.api.serializers import (
    MachineCreateSerializer,
    MachineSerializer,
    MachineUpdateSerializer,
    OperatorCreateSerializer,
    OperatorSerializer,
    OperatorUpdateSerializer,
    ServiceTypeSerializer,
    UnavailabilityCreateSerializer,
    UnavailabilitySerializer,
)
from apps.common.errors import NotFound, ValidationFailed
from apps.common.permissions import HasRole, require_role
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

Staff = [IsAuthenticated, HasRole("OWNER", "MANAGER")]
Writers = [IsAuthenticated, HasRole("OWNER", "MANAGER", "MECHANIC")]


class ServiceTypeListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: ServiceTypeSerializer(many=True)})
    def get(self, request):
        qs = selectors.list_service_types(
            active_only=request.query_params.get("active") in ("1", "true", "yes")
        )
        return Response(ServiceTypeSerializer(qs, many=True).data)


class MachineListCreateView(APIView):
    permission_classes = Writers

    @extend_schema(responses={200: MachineSerializer(many=True)})
    def get(self, request):
        qs = selectors.list_machines(
            machine_type=request.query_params.get("machine_type"),
            status=request.query_params.get("status"),
        )
        return Response(MachineSerializer(qs, many=True).data)

    @extend_schema(request=MachineCreateSerializer, responses={201: MachineSerializer})
    def post(self, request):
        require_role(request.user, "OWNER", "MANAGER")
        serializer = MachineCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        village_id = data.pop("home_village_id", None)
        if village_id is not None:
            from apps.farmers.selectors import get_village

            village = get_village(village_id)
            if village is None:
                raise ValidationFailed(fields={"home_village_id": ["Village not found."]})
            data["home_village"] = village
        machine = services.create_machine(actor=request.user, **data)
        machine = selectors.get_machine(machine.pk)
        return Response(MachineSerializer(machine).data, status=201)


class MachineDetailView(APIView):
    permission_classes = Writers

    @extend_schema(responses={200: MachineSerializer})
    def get(self, request, pk):
        machine = selectors.get_machine(pk)
        if machine is None:
            raise NotFound("Machine not found.")
        return Response(MachineSerializer(machine).data)

    @extend_schema(request=MachineUpdateSerializer, responses={200: MachineSerializer})
    def patch(self, request, pk):
        machine = services.get_machine_or_404(pk)
        serializer = MachineUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        has_village = "home_village_id" in data
        village_id = data.pop("home_village_id", None)
        if has_village and village_id is None:
            data["home_village"] = None
        elif village_id is not None:
            from apps.farmers.selectors import get_village

            village = get_village(village_id)
            if village is None:
                raise ValidationFailed(fields={"home_village_id": ["Village not found."]})
            data["home_village"] = village
        machine = services.update_machine(machine, actor=request.user, **data)
        return Response(MachineSerializer(machine).data)


class OperatorListCreateView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OperatorSerializer(many=True)})
    def get(self, request):
        qs = selectors.list_operators(
            active_only=request.query_params.get("active") in ("1", "true", "yes")
        )
        return Response(OperatorSerializer(qs, many=True).data)

    @extend_schema(request=OperatorCreateSerializer, responses={201: OperatorSerializer})
    def post(self, request):
        serializer = OperatorCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        village_id = data.pop("home_village_id", None)
        user_id = data.pop("user_id", None)
        user = None
        if user_id is not None:
            user = User.objects.filter(pk=user_id).first()
            if user is None:
                raise ValidationFailed(fields={"user_id": ["User not found."]})
        if village_id is not None:
            from apps.farmers.selectors import get_village

            village = get_village(village_id)
            if village is None:
                raise ValidationFailed(fields={"home_village_id": ["Village not found."]})
            data["home_village"] = village
        if user is not None:
            data["user"] = user
        operator = services.create_operator(actor=request.user, **data)
        operator = selectors.get_operator(operator.pk)
        return Response(OperatorSerializer(operator).data, status=201)


class OperatorDetailView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OperatorSerializer})
    def get(self, request, pk):
        operator = selectors.get_operator(pk)
        if operator is None:
            raise NotFound("Operator not found.")
        return Response(OperatorSerializer(operator).data)

    @extend_schema(request=OperatorUpdateSerializer, responses={200: OperatorSerializer})
    def patch(self, request, pk):
        operator = services.get_operator_or_404(pk)
        serializer = OperatorUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        if "home_village_id" in data:
            village_id = data.pop("home_village_id")
            if village_id is None:
                data["home_village"] = None
            else:
                from apps.farmers.selectors import get_village

                village = get_village(village_id)
                if village is None:
                    raise ValidationFailed(fields={"home_village_id": ["Village not found."]})
                data["home_village"] = village
        operator = services.update_operator(operator, actor=request.user, **data)
        operator = selectors.get_operator(operator.pk)
        return Response(OperatorSerializer(operator).data)


class OperatorUnavailabilityView(APIView):
    permission_classes = [IsAuthenticated, HasRole("OWNER", "MANAGER", "OPERATOR")]

    @extend_schema(responses={200: UnavailabilitySerializer(many=True)})
    def get(self, request, pk):
        operator = services.get_operator_or_404(pk)
        if request.user.role == "OPERATOR":
            own = operator.user_id and operator.user_id == request.user.pk
            if not own:
                raise NotFound("Operator not found.")
        return Response(
            UnavailabilitySerializer(selectors.list_unavailability(operator), many=True).data
        )

    @extend_schema(
        request=UnavailabilityCreateSerializer, responses={201: UnavailabilitySerializer}
    )
    def post(self, request, pk):
        operator = services.get_operator_or_404(pk)
        if request.user.role == "OPERATOR":
            own = operator.user_id and operator.user_id == request.user.pk
            if not own:
                raise NotFound("Operator not found.")
        serializer = UnavailabilityCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        leave = services.add_unavailability(
            operator,
            period=(data["start"], data["end"]),
            reason=data["reason"],
            actor=request.user,
        )
        return Response(UnavailabilitySerializer(leave).data, status=201)
