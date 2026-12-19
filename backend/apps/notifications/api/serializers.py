"""Outbox response payload builders and request serializers (views stay thin)."""

from __future__ import annotations

from apps.notifications import selectors
from apps.notifications.models import Outbox
from rest_framework import serializers


class MarkSentSerializer(serializers.Serializer):
    via = serializers.ChoiceField(choices=["WHATSAPP", "SMS", "WA_LINK", "OTHER"], required=False)


def outbox_payload(row: Outbox) -> dict:
    return {
        "message_id": row.pk,
        "farmer": (
            {
                "id": row.farmer_id,
                "name": row.farmer.name,
                "village": row.farmer.village.name if row.farmer.village_id else None,
            }
            if row.farmer_id and getattr(row, "farmer", None)
            else None
        ),
        "phone": row.phone,
        "template_code": row.template_code,
        "payload": row.payload,
        "rendered_text": row.rendered_text,
        "channel": row.channel,
        "status": row.status,
        "attempts": row.attempts,
        "next_attempt_at": row.next_attempt_at.isoformat() if row.next_attempt_at else None,
        "dedupe_key": row.dedupe_key,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
        "wa_url": selectors.wa_url_for(row),
    }


__all__ = ["MarkSentSerializer", "outbox_payload"]
