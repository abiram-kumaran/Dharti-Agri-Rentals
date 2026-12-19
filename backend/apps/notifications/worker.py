"""Outbox worker logic + timed scans (called by ``manage.py run_worker``).

Outbox claiming uses ``SELECT ... FOR UPDATE SKIP LOCKED`` inside one transaction per batch:
two workers can run side by side without ever delivering the same row. Failed sends retry
with 1 / 5 / 30 minute backoff and become ``DEAD`` after 5 attempts. Timed scans are
idempotent via unique dedupe keys so a crash/restart cannot double-message a farmer.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from apps.notifications.models import Outbox
from apps.notifications.senders import get_sender
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger("dharti.notifications")

MAX_ATTEMPTS = 5
BACKOFF_MINUTES = (1, 5, 30, 30)


def _backoff_for(attempt: int) -> timedelta:
    index = max(0, min(attempt - 1, len(BACKOFF_MINUTES) - 1))
    return timedelta(minutes=BACKOFF_MINUTES[index])


def process_outbox_batch(
    *,
    sender=None,
    now=None,
    batch_size: int = 20,
) -> dict:
    """Claim and deliver up to ``batch_size`` due outbox rows.

    Rows are locked with ``FOR UPDATE SKIP LOCKED`` so concurrent workers never overlap.
    Returns ``{"processed", "sent", "failed", "dead"}``.
    """
    moment = now or timezone.now()
    sender = sender or get_sender()
    result = {"processed": 0, "sent": 0, "failed": 0, "dead": 0}
    if batch_size <= 0:
        return result
    with transaction.atomic():
        rows = list(
            Outbox.objects.select_for_update(skip_locked=True)
            .filter(
                status__in=[Outbox.Status.PENDING, Outbox.Status.FAILED],
                next_attempt_at__lte=moment,
            )
            .order_by("next_attempt_at", "message_id")[:batch_size]
        )
        for row in rows:
            result["processed"] += 1
            row.attempts = row.attempts + 1
            try:
                sender.send(row)
            except Exception as exc:  # sender failures are recorded, never crash the worker
                if row.attempts >= MAX_ATTEMPTS:
                    row.status = Outbox.Status.DEAD
                    row.next_attempt_at = moment
                    result["dead"] += 1
                else:
                    row.status = Outbox.Status.FAILED
                    row.next_attempt_at = moment + _backoff_for(row.attempts)
                    result["failed"] += 1
                row.save(update_fields=["status", "attempts", "next_attempt_at"])
                logger.warning(
                    "outbox_send_failed id=%s attempts=%s status=%s error=%s",
                    row.pk,
                    row.attempts,
                    row.status,
                    exc.__class__.__name__,
                )
                continue
            row.status = Outbox.Status.SENT
            row.sent_at = moment
            row.next_attempt_at = moment
            row.save(update_fields=["status", "attempts", "sent_at", "next_attempt_at"])
            result["sent"] += 1
    return result


def process_outbox(*, sender=None, now=None, batch_size: int = 20, max_batches: int = 50) -> dict:
    """Drain due outbox rows batch by batch until a batch processes nothing."""
    totals = {"processed": 0, "sent": 0, "failed": 0, "dead": 0}
    for _ in range(max_batches):
        batch = process_outbox_batch(sender=sender, now=now, batch_size=batch_size)
        for key in totals:
            totals[key] += batch[key]
        if batch["processed"] < batch_size:
            break
    return totals


# --------------------------------------------------------------------------- timed scans


def _service_lead_phone() -> str | None:
    """Recipient for machine service alerts: first active MECHANIC, else MANAGER, else OWNER."""
    from apps.accounts.models import Role, User

    for role in (Role.MECHANIC, Role.MANAGER, Role.OWNER):
        phone = (
            User.objects.filter(role=role, is_active=True)
            .order_by("id")
            .values_list("phone", flat=True)
            .first()
        )
        if phone:
            return phone
    return None


def _enqueue_if_new(template_code: str, *, dedupe_key: str, context: dict, **kwargs) -> bool:
    from apps.notifications.models import Outbox
    from apps.notifications.services import enqueue

    if Outbox.objects.filter(dedupe_key=dedupe_key).exists():
        return False
    enqueue(template_code, payload=context, dedupe_key=dedupe_key, **kwargs)
    return True


def scan_service_due(*, now=None) -> int:
    """Hourly service-due scan: alert lead once per machine + level + IST day (docs/04 §4.9)."""
    from apps.catalog.models import Machine
    from apps.maintenance import selectors as maintenance_selectors
    from apps.scheduling.allocator import ZONE

    moment = now or timezone.now()
    day_key = moment.astimezone(ZONE).date().isoformat()
    phone = _service_lead_phone()
    if phone is None:
        return 0
    created = 0
    rows = maintenance_selectors.list_due_machines(status="DUE_SOON,OVERDUE,HARD_STOP")
    if not rows:
        return 0
    machines = Machine.objects.select_related("home_village").in_bulk(
        [row["machine_id"] for row in rows]
    )
    for row in rows:
        machine = machines.get(row["machine_id"])
        level = row["status"]
        dedupe_key = f"service-due:{row['machine_id']}:{level}:{day_key}"
        village = (
            machine.home_village.name
            if machine is not None and machine.home_village_id
            else "Indore"
        )
        description = (
            f"Service {level}: {row['hours_since_service']} h since service"
            f" (interval {row['service_interval_hours']} h)"
        )
        if _enqueue_if_new(
            "MECHANIC_ALERT",
            dedupe_key=dedupe_key,
            context={
                "machine": row["asset_code"],
                "description": description,
                "village": village,
            },
            phone=phone,
        ):
            created += 1
    return created


def run_hourly_scans(*, now=None) -> dict:
    """All timed scans: service due, overdue tools, invoice reminders (all idempotent)."""
    from apps.billing.services import run_invoice_reminder_scan
    from apps.tools.services import send_overdue_reminders

    moment = now or timezone.now()
    service_due = scan_service_due(now=moment)
    tools_overdue = send_overdue_reminders(now=moment)
    reminders = run_invoice_reminder_scan(now=moment)
    return {
        "service_due": service_due,
        "tools_overdue": tools_overdue,
        "invoice_reminders": reminders,
    }


__all__ = [
    "BACKOFF_MINUTES",
    "MAX_ATTEMPTS",
    "process_outbox",
    "process_outbox_batch",
    "run_hourly_scans",
    "scan_service_due",
]
