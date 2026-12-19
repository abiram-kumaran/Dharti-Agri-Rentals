"""Message outbox read helpers + wa.me manual-send URL builder."""

from __future__ import annotations

from urllib.parse import quote

from apps.notifications.models import Outbox
from django.db.models import QuerySet


def list_outbox(
    *,
    status: str | None = None,
    template_code: str | None = None,
    phone: str | None = None,
) -> QuerySet[Outbox]:
    qs = Outbox.objects.select_related("farmer__village").order_by("-created_at", "-message_id")
    if status:
        qs = qs.filter(status=status)
    if template_code:
        qs = qs.filter(template_code=template_code)
    if phone:
        qs = qs.filter(phone=phone)
    return qs


def get_outbox(message_id) -> Outbox | None:
    return Outbox.objects.select_related("farmer__village").filter(pk=message_id).first()


def build_wa_url(phone: str, text: str) -> str:
    """Click-to-chat URL used for manual sends on the Messages screen (docs/05)."""
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    if len(digits) == 10:
        digits = f"91{digits}"
    return f"https://wa.me/{digits}?text={quote(text, safe='')}"


def wa_url_for(outbox: Outbox) -> str:
    return build_wa_url(outbox.phone, outbox.rendered_text)


__all__ = ["build_wa_url", "get_outbox", "list_outbox", "wa_url_for"]
