"""F2 Fairness Ledger helpers (additive; reuse existing queue ordering & set_priority)."""

from __future__ import annotations

from collections import defaultdict

from apps.common.audit import audit
from apps.common.errors import NotFound, ValidationFailed
from apps.common.permissions import require_role
from apps.notifications.services import enqueue
from apps.scheduling import selectors, services
from apps.scheduling.allocator import ZONE
from apps.scheduling.models import Booking, QueueOverride
from django.db import transaction


def _position_for_token(token_no: int, service_code: str) -> int:
    rows = selectors.queue(service=service_code)
    for row in rows:
        if row["token_no"] == token_no:
            return int(row["position"])
    return 0


def village_queue_board(*, service: str | None = None, village: str | None = None) -> dict:
    """Read-only queue board grouped by service and village (no phone or full name)."""
    rows = selectors.queue(service=service)
    if village:
        target = village.strip().lower()
        rows = [r for r in rows if r["village"].lower() == target]
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in rows:
        grouped[(row["service"]["code"], row["village"])].append(
            {
                "token_no": row["token_no"],
                "first_name": row["first_name"],
                "village": row["village"],
                "service": row["service"],
                "position": row["position"],
                "waitlist_position": row["waitlist_position"],
                "status": row["status"],
                "priority_tier": row["priority_tier"],
                "estimated_start": row["estimated_start"],
            }
        )
    boards = [
        {
            "service_code": svc_code,
            "village": vname,
            "count": len(items),
            "entries": items,
        }
        for (svc_code, vname), items in sorted(grouped.items())
    ]
    return {"total_entries": len(rows), "boards": boards}


@transaction.atomic
def send_queue_position_notices(*, service: str | None = None, actor=None) -> dict:
    """Enqueue draft Hindi QUEUE_POSITION notices for waiting bookings (deduped by rank)."""
    require_role(actor, "OWNER", "MANAGER")
    rows = selectors.queue(service=service)
    waiting = [r for r in rows if r["waitlist_position"] is not None]
    tokens = [r["token_no"] for r in waiting]
    bookings = {
        b.token_no: b
        for b in Booking.objects.filter(token_no__in=tokens).select_related(
            "farmer", "field__village", "service_type"
        )
    }
    sent = 0
    skipped = 0
    for row in waiting:
        booking = bookings.get(row["token_no"])
        if booking is None:
            continue
        pos = int(row["waitlist_position"])
        dedupe = f"queue-pos:{booking.token_no}:{booking.service_type.code}:{pos}"
        eta_str = (
            booking.estimated_start.astimezone(ZONE).strftime("%d-%m-%Y")
            if booking.estimated_start
            else "जल्द सूचित करेंगे"
        )
        from apps.notifications.models import Outbox

        if Outbox.objects.filter(dedupe_key=dedupe).exists():
            skipped += 1
            continue
        enqueue(
            "QUEUE_POSITION",
            farmer=booking.farmer,
            payload={
                "farmer_name": booking.farmer.name,
                "service_name": booking.service_type.name_hi or booking.service_type.name,
                "position": pos,
                "token_no": booking.token_no,
                "village": booking.field.village.name,
                "eta_date": eta_str,
            },
            dedupe_key=dedupe,
            phone=booking.farmer.phone,
        )
        sent += 1
    audit(
        actor,
        "queue_board",
        service or "ALL",
        "NOTIFY_POSITIONS",
        after={"queued": sent, "skipped_duplicate": skipped},
    )
    return {"queued": sent, "skipped_duplicate": skipped}


@transaction.atomic
def override_with_fairness_log(booking, *, to_tier: int, reason: str, actor) -> QueueOverride:
    """Validated fairness override: wraps existing ``set_priority`` and logs position delta."""
    require_role(actor, "OWNER", "MANAGER")
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 10:
        raise ValidationFailed(
            fields={
                "reason": ["A reason of at least 10 characters is required for queue overrides."]
            }
        )
    obj = (
        Booking.objects.select_related("service_type")
        .filter(pk=booking.pk if isinstance(booking, Booking) else booking)
        .first()
    )
    if obj is None:
        raise NotFound("Booking not found.")
    prev_pos = _position_for_token(obj.token_no, obj.service_type.code)
    services.set_priority(obj, to_tier=to_tier, reason=clean_reason, actor=actor)
    new_pos = _position_for_token(obj.token_no, obj.service_type.code)
    entry = QueueOverride.objects.create(
        booking=obj,
        previous_position=prev_pos,
        new_position=new_pos,
        reason=clean_reason,
        actor=actor if getattr(actor, "pk", None) else None,
    )
    audit(
        actor,
        "queue_override",
        entry.pk,
        "FAIRNESS_OVERRIDE",
        before={"position": prev_pos},
        after={"position": new_pos, "token_no": obj.token_no, "to_tier": to_tier},
        reason=clean_reason,
    )
    return entry


def list_fairness_overrides(limit: int = 100) -> list[dict]:
    rows = QueueOverride.objects.select_related(
        "booking__farmer", "booking__field__village", "booking__service_type", "actor"
    ).order_by("-created_at", "-id")[:limit]
    return [
        {
            "id": r.pk,
            "token_no": r.booking.token_no,
            "first_name": (r.booking.farmer.name or "").split(" ")[0],
            "village": r.booking.field.village.name,
            "service_code": r.booking.service_type.code,
            "previous_position": r.previous_position,
            "new_position": r.new_position,
            "reason": r.reason,
            "actor": r.actor.name if r.actor else None,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
