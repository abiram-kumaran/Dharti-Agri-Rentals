"""Read side for operations: jobs, operator assignment list, idle events, fuel logs."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from apps.operations.models import FuelLog, Job
from apps.scheduling.allocator import ZONE
from apps.scheduling.models import Assignment
from django.db.models import QuerySet
from django.utils import timezone


def get_job(job_id) -> Job | None:
    return (
        Job.objects.select_related(
            "assignment__booking__farmer__village",
            "assignment__booking__field__village",
            "assignment__booking__service_type",
            "assignment__machine",
            "assignment__implement",
            "assignment__operator__user",
            "invoice",
        )
        .prefetch_related("idle_events", "fuel_logs")
        .filter(pk=job_id)
        .first()
    )


def list_jobs(
    *,
    status: str | None = None,
    operator_user=None,
    assignment_id: int | None = None,
) -> QuerySet[Job]:
    qs = Job.objects.select_related(
        "assignment__booking__farmer",
        "assignment__booking__field__village",
        "assignment__booking__service_type",
        "assignment__machine",
        "assignment__implement",
        "assignment__operator",
        "invoice",
    ).prefetch_related("idle_events")
    if status:
        qs = qs.filter(status=status)
    if assignment_id:
        qs = qs.filter(assignment_id=assignment_id)
    if operator_user is not None:
        qs = qs.filter(assignment__operator__user=operator_user)
    return qs.order_by("-started_at", "-id")


def in_progress_jobs_for_machine(machine) -> QuerySet[Job]:
    """Jobs still actively running on a machine (used by the breakdown flow)."""
    from django.db.models import Q

    machine_id = getattr(machine, "pk", machine)
    return (
        Job.objects.select_related("assignment__booking__farmer")
        .filter(
            status=Job.Status.STARTED,
            assignment__status=Assignment.Status.IN_PROGRESS,
        )
        .filter(Q(assignment__machine_id=machine_id) | Q(assignment__implement_id=machine_id))
        .order_by("id")
    )


def get_idle_event(pk) -> object | None:
    from apps.operations.models import IdleEvent

    return IdleEvent.objects.select_related("job", "decided_by").filter(pk=pk).first()


def day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=ZONE)
    return start, start + timedelta(days=1)


def operator_assignments(*, operator_user, on_date: date | None = None) -> QuerySet[Assignment]:
    """An operator's assignments for one IST day (or upcoming when no date given)."""
    qs = (
        Assignment.objects.filter(operator__user=operator_user)
        .exclude(status=Assignment.Status.CANCELLED)
        .select_related(
            "booking__farmer__village",
            "booking__field__village",
            "booking__service_type",
            "machine",
            "implement",
            "operator",
        )
        .prefetch_related("job")
        .order_by("work_period")
    )
    if on_date is not None:
        start, end = day_bounds(on_date)
        return qs.filter(work_period__overlap=(start, end))
    today_start, _ = day_bounds(timezone.localdate())
    return qs.filter(work_period__endswith__gte=today_start)


def list_fuel_logs(
    *,
    machine_id: int | None = None,
    job_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> QuerySet[FuelLog]:
    qs = FuelLog.objects.select_related(
        "machine", "job__assignment__booking__farmer", "filled_by"
    ).order_by("-filled_at", "-id")
    if machine_id:
        qs = qs.filter(machine_id=machine_id)
    if job_id:
        qs = qs.filter(job_id=job_id)
    if date_from:
        qs = qs.filter(filled_at__gte=day_bounds(date_from)[0])
    if date_to:
        qs = qs.filter(filled_at__lt=day_bounds(date_to)[1])
    return qs


def fuel_anomalies(*, flagged_only: bool = True) -> list[dict]:
    """Read ``v_fuel_anomalies`` (owned by reporting/C; PB supplies the fuel rows)."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT fuel_log_id, machine_id, asset_code, filled_at, litres,
                   hours_since_prev_fill, litres_per_hour, flag_no_job,
                   flag_high_consumption
            FROM v_fuel_anomalies
            ORDER BY filled_at DESC NULLS LAST, fuel_log_id DESC
            """
        )
        rows = cursor.fetchall()
    out = []
    for row in rows:
        item = {
            "fuel_log_id": row[0],
            "machine_id": row[1],
            "asset_code": row[2],
            "filled_at": row[3].isoformat() if row[3] else None,
            "litres": str(row[4]) if row[4] is not None else None,
            "hours_since_prev_fill": str(row[5]) if row[5] is not None else None,
            "litres_per_hour": str(row[6]) if row[6] is not None else None,
            "flag_no_job": row[7],
            "flag_high_consumption": row[8],
        }
        if flagged_only and not (item["flag_no_job"] or item["flag_high_consumption"]):
            continue
        out.append(item)
    return out
