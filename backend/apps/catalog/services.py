"""Catalog services: machines, operators, leave (with allocator rerun), group rates."""

from __future__ import annotations

from datetime import date, datetime

from apps.catalog import selectors
from apps.catalog.models import (
    GroupRate,
    Machine,
    Operator,
    OperatorUnavailability,
    ServiceType,
)
from apps.catalog.validators import validate_non_negative, validate_positive
from apps.common.audit import audit
from apps.common.errors import NotFound, ValidationFailed
from apps.farmers.models import FarmerGroup
from django.db import IntegrityError, transaction
from django.utils import timezone

MACHINE_TYPES = set(Machine.MachineType.values)
MACHINE_KINDS = set(Machine.Kind.values)
MACHINE_STATUSES = set(Machine.Status.values)


def _parse_dt(value) -> datetime:
    if isinstance(value, datetime):
        return value
    from django.utils.dateparse import parse_datetime

    parsed = parse_datetime(str(value))
    if parsed is None:
        raise ValidationFailed(fields={"period": ["Enter a valid ISO-8601 datetime."]})
    return timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed


@transaction.atomic
def create_machine(*, actor=None, **data) -> Machine:
    asset_code = (data.get("asset_code") or "").strip()
    if not asset_code:
        raise ValidationFailed(fields={"asset_code": ["This field is required."]})
    if Machine.objects.filter(asset_code=asset_code).exists():
        raise ValidationFailed(fields={"asset_code": ["A machine with this code exists."]})
    kind = data.get("kind")
    machine_type = data.get("machine_type")
    status = data.get("status") or Machine.Status.AVAILABLE
    if kind not in MACHINE_KINDS:
        raise ValidationFailed(fields={"kind": ["Invalid machine kind."]})
    if machine_type not in MACHINE_TYPES:
        raise ValidationFailed(fields={"machine_type": ["Invalid machine type."]})
    if status not in MACHINE_STATUSES:
        raise ValidationFailed(fields={"status": ["Invalid machine status."]})
    interval = data.get("service_interval_hours")
    if kind == Machine.Kind.IMPLEMENT and interval is not None:
        raise ValidationFailed(
            fields={"service_interval_hours": ["Implements do not carry a service interval."]}
        )
    if kind != Machine.Kind.IMPLEMENT and interval is None:
        raise ValidationFailed(
            fields={"service_interval_hours": ["Power units need a service interval (hours)."]}
        )
    engine_hours = validate_non_negative(data.get("engine_hours") or 0, "engine_hours")
    last_service = validate_non_negative(data.get("last_service_hours") or 0, "last_service_hours")
    if interval is not None:
        interval = validate_positive(interval, "service_interval_hours")
    try:
        with transaction.atomic():
            machine = Machine.objects.create(
                asset_code=asset_code,
                kind=kind,
                machine_type=machine_type,
                status=status,
                engine_hours=engine_hours,
                service_interval_hours=interval,
                last_service_hours=last_service,
                home_village=data.get("home_village"),
            )
    except IntegrityError as exc:
        raise ValidationFailed(fields={"asset_code": ["A machine with this code exists."]}) from exc
    audit(actor, "machine", machine.pk, "CREATE", after={"asset_code": machine.asset_code})
    return machine


@transaction.atomic
def update_machine(machine: Machine, *, actor=None, **data) -> Machine:
    before = {
        "status": machine.status,
        "service_interval_hours": str(machine.service_interval_hours),
    }
    if "status" in data:
        if data["status"] not in MACHINE_STATUSES:
            raise ValidationFailed(fields={"status": ["Invalid machine status."]})
        machine.status = data["status"]
    if "service_interval_hours" in data:
        interval = data["service_interval_hours"]
        if machine.kind == Machine.Kind.IMPLEMENT and interval is not None:
            raise ValidationFailed(
                fields={"service_interval_hours": ["Implements do not carry a service interval."]}
            )
        machine.service_interval_hours = (
            validate_positive(interval, "service_interval_hours") if interval is not None else None
        )
    if "engine_hours" in data and data["engine_hours"] is not None:
        machine.engine_hours = validate_non_negative(data["engine_hours"], "engine_hours")
    if "last_service_hours" in data and data["last_service_hours"] is not None:
        machine.last_service_hours = validate_non_negative(
            data["last_service_hours"], "last_service_hours"
        )
    if "home_village" in data:
        machine.home_village = data["home_village"]
    machine.save()
    audit(
        actor,
        "machine",
        machine.pk,
        "UPDATE",
        before=before,
        after={
            "status": machine.status,
            "service_interval_hours": str(machine.service_interval_hours),
        },
    )
    return machine


@transaction.atomic
def create_operator(*, name: str, actor=None, **data) -> Operator:
    cleaned = (name or "").strip()
    if len(cleaned) < 2:
        raise ValidationFailed(fields={"name": ["Enter the operator's name."]})
    wage = validate_non_negative(
        data.get("hourly_wage") if data.get("hourly_wage") is not None else 0, "hourly_wage"
    )
    operator = Operator.objects.create(
        name=cleaned,
        user=data.get("user"),
        hourly_wage=wage,
        home_village=data.get("home_village"),
        is_active=data.get("is_active", True),
    )
    audit(actor, "operator", operator.pk, "CREATE", after={"name": operator.name})
    return operator


@transaction.atomic
def update_operator(operator: Operator, *, actor=None, **data) -> Operator:
    before = {"is_active": operator.is_active, "hourly_wage": str(operator.hourly_wage)}
    if "name" in data and data["name"]:
        operator.name = data["name"].strip()
    if "hourly_wage" in data and data["hourly_wage"] is not None:
        operator.hourly_wage = validate_non_negative(data["hourly_wage"], "hourly_wage")
    if "is_active" in data:
        operator.is_active = bool(data["is_active"])
    if "home_village" in data:
        operator.home_village = data["home_village"]
    operator.save()
    audit(
        actor,
        "operator",
        operator.pk,
        "UPDATE",
        before=before,
        after={"is_active": operator.is_active, "hourly_wage": str(operator.hourly_wage)},
    )
    return operator


@transaction.atomic
def add_unavailability(
    operator: Operator,
    *,
    period,
    reason: str,
    actor=None,
    rerun: bool = True,
) -> OperatorUnavailability:
    """Record operator leave (GiST exclusion blocks overlapping rows), then replan.

    Any not-yet-started CONFIRMED assignment of this operator overlapping the leave is
    cancelled (reason OPERATOR_LEAVE); its booking returns to WAITLISTED keeping its
    original queue_ts, then the allocator reruns to place it elsewhere (docs/04 §4.3).
    """
    if not (reason or "").strip():
        raise ValidationFailed(fields={"reason": ["Give a reason for the leave."]})
    from psycopg.types.range import Range

    start = _parse_dt(period[0]) if isinstance(period, (list, tuple)) else _parse_dt(period.lower)
    end = _parse_dt(period[1]) if isinstance(period, (list, tuple)) else _parse_dt(period.upper)
    if start >= end:
        raise ValidationFailed(fields={"period": ["Leave must end after it starts."]})
    rng = Range(start, end, bounds="[)")
    try:
        with transaction.atomic():
            leave = OperatorUnavailability.objects.create(
                operator=operator, period=rng, reason=reason.strip()
            )
    except IntegrityError as exc:
        if "no_operator_unavailability_overlap" in str(exc):
            raise ValidationFailed(
                fields={"period": ["This operator already has overlapping leave."]}
            ) from exc
        raise
    audit(
        actor,
        "operator_unavailability",
        leave.pk,
        "CREATE",
        after={"operator": operator.name, "start": start.isoformat(), "end": end.isoformat()},
        reason=reason.strip(),
    )
    if rerun:
        from apps.scheduling.services import replan_for_operator_leave

        replan_for_operator_leave(operator=operator, leave_period=rng, actor=actor)
    return leave


@transaction.atomic
def create_service_type(*, actor=None, **data) -> ServiceType:
    code = (data.get("code") or "").strip()
    if code not in ServiceType.Code.values:
        raise ValidationFailed(fields={"code": ["Invalid service code."]})
    if ServiceType.objects.filter(code=code).exists():
        raise ValidationFailed(fields={"code": ["A service type with this code exists."]})
    st = ServiceType.objects.create(
        code=code,
        name=data.get("name") or code.replace("_", " ").title(),
        name_hi=data.get("name_hi") or data.get("name") or code,
        pricing_unit=data.get("pricing_unit") or ServiceType.PricingUnit.HOUR,
        base_rate=validate_non_negative(data.get("base_rate") or 0, "base_rate"),
        needs_power_unit=data.get("needs_power_unit", True),
        implement_type=data.get("implement_type"),
        needs_operator=data.get("needs_operator", True),
        est_acres_per_hour=(
            validate_positive(data["est_acres_per_hour"], "est_acres_per_hour")
            if data.get("est_acres_per_hour") is not None
            else None
        ),
        is_agricultural=data.get("is_agricultural", True),
        active=data.get("active", True),
    )
    audit(actor, "service_type", st.pk, "CREATE", after={"code": st.code})
    return st


def set_group_rates(group: FarmerGroup, rates: list[dict], *, actor=None) -> list[GroupRate]:
    """Upsert agreed group rates keyed by (group, service_type, valid_from).

    PUT semantics: entries sent are created/updated; rows already stored for the same
    (group, service_type, valid_from) are overwritten. Other history rows are kept.
    """
    with transaction.atomic():
        saved: list[GroupRate] = []
        for idx, item in enumerate(rates):
            service = item.get("service_type")
            if isinstance(service, str):
                service = selectors.get_service_type(service)
            if service is None:
                raise ValidationFailed(fields={f"rates.{idx}.service_type": ["Unknown service."]})
            rate = validate_non_negative(item.get("rate"), f"rates.{idx}.rate")
            valid_from = item.get("valid_from") or date.today()
            valid_to = item.get("valid_to")
            if valid_to is not None and valid_to < valid_from:
                raise ValidationFailed(
                    fields={f"rates.{idx}.valid_to": ["Must be on or after valid_from."]}
                )
            row, _ = GroupRate.objects.update_or_create(
                group=group,
                service_type=service,
                valid_from=valid_from,
                defaults={"rate": rate, "valid_to": valid_to},
            )
            saved.append(row)
        audit(
            actor,
            "farmer_group",
            group.pk,
            "SET_RATES",
            after={"count": len(saved)},
        )
        return saved


def get_machine_or_404(machine_id) -> Machine:
    machine = selectors.get_machine(machine_id)
    if machine is None:
        raise NotFound("Machine not found.")
    return machine


def get_operator_or_404(operator_id) -> Operator:
    operator = selectors.get_operator(operator_id)
    if operator is None:
        raise NotFound("Operator not found.")
    return operator
