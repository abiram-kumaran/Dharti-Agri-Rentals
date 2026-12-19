"""Notification outbox service (insert-only; called inside the business transaction)."""

from __future__ import annotations

from apps.notifications import templates
from apps.notifications.models import Outbox


def queue_message(
    *,
    farmer=None,
    phone: str,
    template_code: str,
    context: dict,
    channel: str = Outbox.Channel.WHATSAPP,
    dedupe_key: str | None = None,
) -> Outbox:
    """Render the Hindi text and insert a PENDING Outbox row (never sends here).

    Callers must invoke this inside their ``@transaction.atomic`` service so a rollback
    leaves no outbox row (T13). ``dedupe_key`` UNIQUE makes reminder scans idempotent.
    """
    rendered = templates.render(template_code, context)
    if farmer is not None and not phone:
        phone = farmer.phone
    return Outbox.objects.create(
        farmer=farmer,
        phone=phone,
        template_code=template_code,
        payload=context,
        rendered_text=rendered,
        channel=channel,
        dedupe_key=dedupe_key,
    )
