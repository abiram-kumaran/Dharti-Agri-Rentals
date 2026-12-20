"""Notification outbox service (insert-only; called inside the business transaction)."""

from __future__ import annotations

from apps.notifications import templates
from apps.notifications.models import Outbox


def enqueue(
    template_code: str,
    farmer=None,
    payload: dict | None = None,
    dedupe_key: str | None = None,
    *,
    phone: str | None = None,
    channel: str = Outbox.Channel.WHATSAPP,
) -> Outbox:
    """Render the Hindi text and insert a PENDING Outbox row (never sends here).

    Agreed cross-app signature for C/PB: ``enqueue(template_code, farmer, payload,
    dedupe_key)``. Callers must invoke this inside their ``@transaction.atomic`` service so
    a rollback leaves no outbox row (T13). ``dedupe_key`` UNIQUE makes scans idempotent:
    a replay returns the existing row instead of duplicating the message.
    """
    if dedupe_key:
        existing = Outbox.objects.filter(dedupe_key=dedupe_key).first()
        if existing is not None:
            return existing
    context = payload or {}
    rendered = templates.render(template_code, context)
    if farmer is not None and not phone:
        phone = farmer.phone
    if not phone:
        from apps.common.errors import ValidationFailed

        raise ValidationFailed(fields={"phone": ["A recipient phone is required."]})
    return Outbox.objects.create(
        farmer=farmer,
        phone=phone,
        template_code=template_code,
        payload=context,
        rendered_text=rendered,
        channel=channel,
        dedupe_key=dedupe_key,
    )


def queue_message(
    *,
    farmer=None,
    phone: str | None = None,
    template_code: str,
    context: dict,
    channel: str = Outbox.Channel.WHATSAPP,
    dedupe_key: str | None = None,
) -> Outbox:
    """Backwards-compatible keyword wrapper used by PA scheduling code."""
    return enqueue(
        template_code,
        farmer=farmer,
        payload=context,
        dedupe_key=dedupe_key,
        phone=phone,
        channel=channel,
    )


# --------------------------------------------------------------------------- outbox operations


def mark_outbox_sent(message_id, *, actor=None):
    """Marks a message as manually sent (wa.me button). Replay is idempotent."""
    from apps.common.audit import audit
    from apps.common.errors import NotFound
    from apps.notifications.models import Outbox
    from django.db import transaction
    from django.utils import timezone

    with transaction.atomic():
        row = Outbox.objects.select_for_update().filter(pk=message_id).first()
        if row is None:
            raise NotFound("Message not found.")
        if row.status == Outbox.Status.SENT:
            return row
        row.status = Outbox.Status.SENT
        row.sent_at = timezone.now()
        row.save(update_fields=["status", "sent_at"])
        audit(
            actor,
            "outbox",
            row.pk,
            "SEND",
            after={
                "template_code": row.template_code,
                "phone": row.phone,
                "status": row.status,
            },
        )
        return row


def retry_outbox(message_id, *, actor=None):
    """Requeues a FAILED/DEAD message immediately (attempt counter reset)."""
    from apps.common.audit import audit
    from apps.common.errors import BusinessRuleError, NotFound
    from apps.notifications.models import Outbox
    from django.db import transaction
    from django.utils import timezone

    with transaction.atomic():
        row = Outbox.objects.select_for_update().filter(pk=message_id).first()
        if row is None:
            raise NotFound("Message not found.")
        if row.status == Outbox.Status.SENT:
            raise BusinessRuleError("ALREADY_SENT", "This message was already sent.")
        before = {"status": row.status, "attempts": row.attempts}
        row.status = Outbox.Status.PENDING
        row.attempts = 0
        row.next_attempt_at = timezone.now()
        row.save(update_fields=["status", "attempts", "next_attempt_at"])
        audit(
            actor,
            "outbox",
            row.pk,
            "RETRY",
            before=before,
            after={"status": row.status, "attempts": row.attempts},
        )
        return row


def acknowledge_notification(*, user, outbox: Outbox) -> tuple[Outbox, object]:
    """Record a per-user acknowledgement receipt without mutating shared Outbox.status."""
    from apps.notifications.models import NotificationReceipt

    receipt, _ = NotificationReceipt.objects.get_or_create(user=user, outbox=outbox)
    return outbox, receipt
