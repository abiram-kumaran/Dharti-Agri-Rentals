"""Employee management endpoints: managers (OWNER write), mechanics & operators (OWNER/MANAGER)."""

from __future__ import annotations

from apps.accounts import services
from apps.accounts.models import Role, User
from apps.catalog import selectors as catalog_selectors
from apps.catalog.api.serializers import OperatorSerializer
from apps.common.permissions import HasRole
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

OwnerOnly = [IsAuthenticated, HasRole("OWNER")]
OwnerOrManager = [IsAuthenticated, HasRole("OWNER", "MANAGER")]


def _staff_user_payload(u: User) -> dict:
    return {
        "id": u.pk,
        "name": u.name,
        "phone": u.phone,
        "role": u.role,
        "is_active": u.is_active,
        "employment_status": u.employment_status,
        "status_reason": u.status_reason,
        "created_at": u.created_at.isoformat(),
    }


def _operator_row_payload(op) -> dict:
    base = OperatorSerializer(op).data
    user = op.user
    base["employment_status"] = (
        user.employment_status if user else ("ACTIVE" if op.is_active else "TERMINATED")
    )
    base["status_reason"] = user.status_reason if user else ""
    return base


class EmployeeListView(APIView):
    """List Managers, Operators, and Mechanics (OWNER & MANAGER only)."""

    permission_classes = OwnerOrManager

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        managers = [
            _staff_user_payload(u)
            for u in User.objects.filter(role=Role.MANAGER).order_by("-is_active", "name", "id")
        ]
        mechanics = [
            _staff_user_payload(u)
            for u in User.objects.filter(role=Role.MECHANIC).order_by("-is_active", "name", "id")
        ]
        operators = [_operator_row_payload(op) for op in catalog_selectors.list_operators()]
        return Response({"managers": managers, "operators": operators, "mechanics": mechanics})


class ManagerCreateView(APIView):
    """OWNER only: create a new Manager account."""

    permission_classes = OwnerOnly

    @extend_schema(request=OpenApiTypes.OBJECT, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        manager = services.create_manager(
            request.user,
            name=str(data.get("name") or ""),
            phone=str(data.get("phone") or ""),
            password=str(data.get("password") or ""),
        )
        return Response(_staff_user_payload(manager), status=201)


class ManagerDetailView(APIView):
    """OWNER only: update/activate/deactivate a Manager account."""

    permission_classes = OwnerOnly

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request, pk: int):
        data = request.data if isinstance(request.data, dict) else {}
        manager = services.update_manager(
            request.user,
            pk,
            name=str(data["name"]) if "name" in data else None,
            is_active=data.get("is_active") if "is_active" in data else None,
            password=str(data["password"]) if data.get("password") else None,
        )
        return Response(_staff_user_payload(manager))


class MechanicCreateView(APIView):
    """OWNER or MANAGER: create a new Mechanic account."""

    permission_classes = OwnerOrManager

    @extend_schema(request=OpenApiTypes.OBJECT, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        mechanic = services.create_mechanic(
            request.user,
            name=str(data.get("name") or ""),
            phone=str(data.get("phone") or ""),
            password=str(data.get("password") or ""),
        )
        return Response(_staff_user_payload(mechanic), status=201)


class MechanicDetailView(APIView):
    """OWNER or MANAGER: edit a Mechanic account."""

    permission_classes = OwnerOrManager

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request, pk: int):
        data = request.data if isinstance(request.data, dict) else {}
        mechanic = services.update_mechanic(
            request.user,
            pk,
            name=str(data["name"]) if "name" in data else None,
            password=str(data["password"]) if data.get("password") else None,
        )
        return Response(_staff_user_payload(mechanic))


class OperatorEmployeeCreateView(APIView):
    """OWNER or MANAGER: create an Operator profile (+ optional login account)."""

    permission_classes = OwnerOrManager

    @extend_schema(request=OpenApiTypes.OBJECT, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        village_id = data.get("home_village_id")
        parsed_village_id = None if village_id in ("", None) else int(village_id)
        operator = services.create_operator_employee(
            request.user,
            name=str(data.get("name") or ""),
            hourly_wage=data.get("hourly_wage", 0),
            home_village_id=parsed_village_id,
            phone=str(data.get("phone") or "") or None,
            password=str(data.get("password") or "") or None,
        )
        operator = catalog_selectors.get_operator(operator.pk)
        return Response(_operator_row_payload(operator), status=201)


class OperatorEmployeeDetailView(APIView):
    """OWNER or MANAGER: update/activate/deactivate an Operator."""

    permission_classes = OwnerOrManager

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def patch(self, request, pk: int):
        data = request.data if isinstance(request.data, dict) else {}
        kwargs: dict = {}
        if "name" in data:
            kwargs["name"] = str(data["name"])
        if "hourly_wage" in data:
            kwargs["hourly_wage"] = data["hourly_wage"]
        if "home_village_id" in data:
            raw_v = data["home_village_id"]
            kwargs["home_village_id"] = None if raw_v in ("", None) else int(raw_v)
        if "is_active" in data:
            kwargs["is_active"] = bool(data["is_active"])
        operator = services.update_operator_employee(request.user, pk, **kwargs)
        operator = catalog_selectors.get_operator(operator.pk)
        return Response(_operator_row_payload(operator))


class EmployeeStatusView(APIView):
    """Suspend, terminate, or reactivate an employee with a required message.

    OWNER can update MANAGER/OPERATOR/MECHANIC; MANAGER can update OPERATOR/MECHANIC only.
    """

    permission_classes = OwnerOrManager

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk: int):
        data = request.data if isinstance(request.data, dict) else {}
        target = services.set_employee_status(
            request.user,
            target_user_id=pk,
            status=str(data.get("status") or ""),
            message=str(data.get("message") or ""),
        )
        return Response(_staff_user_payload(target))


class EmployeeLeaveView(APIView):
    """Grant leave to an employee and send EMPLOYEE_LEAVE notification.

    OWNER can grant leave to MANAGER/OPERATOR/MECHANIC; MANAGER to OPERATOR/MECHANIC only.
    """

    permission_classes = OwnerOrManager

    @extend_schema(request=OpenApiTypes.OBJECT, responses={201: OpenApiTypes.OBJECT})
    def post(self, request, pk: int):
        data = request.data if isinstance(request.data, dict) else {}
        result = services.grant_employee_leave(
            request.user,
            target_user_id=pk,
            start=str(data.get("start") or ""),
            end=str(data.get("end") or ""),
            reason=str(data.get("reason") or ""),
        )
        return Response(result, status=201)
