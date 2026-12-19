"""Read helpers for the fleet catalog."""

from __future__ import annotations

from datetime import date

from apps.catalog.models import GroupRate, Machine, Operator, OperatorUnavailability, ServiceType
from django.db.models import QuerySet


def list_service_types(*, active_only: bool = False) -> QuerySet[ServiceType]:
    qs = ServiceType.objects.all().order_by("code")
    return qs.filter(active=True) if active_only else qs


def get_service_type(code_or_id) -> ServiceType | None:
    qs = ServiceType.objects.all()
    if isinstance(code_or_id, str):
        return qs.filter(code=code_or_id).first()
    return qs.filter(pk=code_or_id).first()


def list_machines(*, machine_type: str | None = None, status: str | None = None):
    qs = Machine.objects.select_related("home_village").order_by("asset_code")
    if machine_type:
        qs = qs.filter(machine_type=machine_type)
    if status:
        qs = qs.filter(status=status)
    return qs


def get_machine(machine_id) -> Machine | None:
    return Machine.objects.select_related("home_village").filter(pk=machine_id).first()


def list_operators(*, active_only: bool = False):
    qs = Operator.objects.select_related("user", "home_village").order_by("name", "id")
    return qs.filter(is_active=True) if active_only else qs


def get_operator(operator_id) -> Operator | None:
    return Operator.objects.select_related("user", "home_village").filter(pk=operator_id).first()


def list_unavailability(operator: Operator) -> QuerySet[OperatorUnavailability]:
    return OperatorUnavailability.objects.filter(operator=operator).order_by("period")


def group_rates(group_id) -> QuerySet[GroupRate]:
    return (
        GroupRate.objects.filter(group_id=group_id)
        .select_related("service_type")
        .order_by("service_type__code", "-valid_from")
    )


def resolve_rate(
    farmer, service_type: ServiceType, on_date: date | None = None, group=None
) -> tuple[object, str]:
    """Delegates to ``apps.billing.selectors.resolve_rate`` (single source for pricing)."""
    from apps.billing.selectors import resolve_rate as billing_resolve_rate

    return billing_resolve_rate(farmer, service_type, on_date=on_date, group=group)
