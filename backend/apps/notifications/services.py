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
