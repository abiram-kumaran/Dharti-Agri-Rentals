"""Maintenance read helpers: service-due status from engine hours (docs/04 §4.9)."""

from __future__ import annotations

from decimal import Decimal

from apps.accounts.selectors import get_setting
from apps.catalog.models import Machine
from apps.maintenance.models import (
    Breakdown,
    Loan,
    PartUsage,
    ServiceRecord,
    SparePart,
    SubsidyClaim,
)
from django.db.models import QuerySet

OK = "OK"
DUE_SOON = "DUE_SOON"
OVERDUE = "OVERDUE"
HARD_STOP = "HARD_STOP"
DUE_LEVELS = [OK, DUE_SOON, OVERDUE, HARD_STOP]


def due_status_for_machine(machine: Machine) -> dict:
    interval = machine.service_interval_hours
    due_soon_hours = Decimal(str(get_setting("SERVICE_DUE_SOON_HOURS")))
    hard_stop_extra = Decimal(str(get_setting("SERVICE_HARD_STOP_EXTRA_HOURS")))
    hours_since = Decimal(str(machine.engine_hours)) - Decimal(str(machine.last_service_hours))
    if interval is None:
        status = OK
    else:
        interval = Decimal(str(interval))
        if hours_since >= interval + hard_stop_extra:
            status = HARD_STOP
        elif hours_since >= interval:
            status = OVERDUE
        elif hours_since >= interval - due_soon_hours:
            status = DUE_SOON
        else:
            status = OK
    remaining = (Decimal(str(interval)) - hours_since) if interval is not None else None
    return {
        "machine_id": machine.pk,
        "asset_code": machine.asset_code,
        "machine_type": machine.machine_type,
        "status": status,
        "level": status,
        "due": status != OK,
        "engine_hours": str(machine.engine_hours),
        "last_service_hours": str(machine.last_service_hours),
        "service_interval_hours": str(interval) if interval is not None else None,
        "hours_since_service": str(hours_since),
        "remaining_hours": str(remaining) if remaining is not None else None,
        "due_soon_hours": str(due_soon_hours),
        "hard_stop_extra_hours": str(hard_stop_extra),
        "pre_season_service_reminder": machine.machine_type == Machine.MachineType.COMBINE,
    }


def list_due_machines(*, status: str | None = None, machine_type: str | None = None) -> list[dict]:
    qs = Machine.objects.select_related("home_village").order_by("asset_code")
    if machine_type:
        qs = qs.filter(machine_type=machine_type)
    rows = [due_status_for_machine(m) for m in qs]
    if status:
        wanted = {s.strip().upper() for s in status.split(",") if s.strip()}
        if wanted:
            rows = [r for r in rows if r["status"] in wanted]
    # Highest urgency first, then asset code.
    order = {HARD_STOP: 0, OVERDUE: 1, DUE_SOON: 2, OK: 3}
    rows.sort(key=lambda r: (order.get(r["status"], 9), r["asset_code"]))
    return rows


def get_breakdown(pk) -> Breakdown | None:
    return (
        Breakdown.objects.select_related(
            "machine__home_village", "job__assignment__booking", "required_part", "reported_by"
        )
        .filter(pk=pk)
        .first()
    )


def list_breakdowns(*, status: str | None = None) -> QuerySet[Breakdown]:
    qs = Breakdown.objects.select_related(
        "machine__home_village", "job__assignment__booking", "required_part", "reported_by"
    ).order_by("-reported_at", "-id")
    if status:
        qs = qs.filter(status=status)
    return qs


def list_service_records(*, machine_id: int | None = None) -> QuerySet[ServiceRecord]:
    qs = ServiceRecord.objects.select_related("machine", "mechanic").order_by("-done_on", "-id")
    if machine_id:
        qs = qs.filter(machine_id=machine_id)
    return qs


def list_parts(*, low_stock: bool = False) -> QuerySet[SparePart]:
    qs = SparePart.objects.all().order_by("name", "id")
    if low_stock:
        from django.db.models import F

        qs = qs.filter(qty_on_hand__lte=F("reorder_level"))
    return qs


def get_part(pk) -> SparePart | None:
    return SparePart.objects.filter(pk=pk).first()


def list_part_usages(*, machine_id: int | None = None, part_id: int | None = None):
    qs = PartUsage.objects.select_related("part", "machine", "breakdown").order_by(
        "-used_on", "-id"
    )
    if machine_id:
        qs = qs.filter(machine_id=machine_id)
    if part_id:
        qs = qs.filter(part_id=part_id)
    return qs


def list_subsidy_claims(*, machine_id: int | None = None, status: str | None = None):
    qs = SubsidyClaim.objects.select_related("machine").order_by("-created_at", "-id")
    if machine_id:
        qs = qs.filter(machine_id=machine_id)
    if status:
        qs = qs.filter(status=status)
    return qs


def list_loans(*, machine_id: int | None = None):
    qs = Loan.objects.select_related("machine").order_by("due_day", "id")
    if machine_id:
        qs = qs.filter(machine_id=machine_id)
    return qs
