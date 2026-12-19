"""Outbox schema guarantees: phone format, dedupe key unique, partial pending index."""

from __future__ import annotations

import pytest
from apps.notifications.models import Outbox
from django.db import IntegrityError, connection, transaction

pytestmark = pytest.mark.django_db


def make_outbox(**overrides) -> Outbox:
    defaults = {
        "phone": "9000000001",
        "template_code": "BOOKING_CONFIRMED",
        "payload": {"token_no": 1},
        "rendered_text": "नमस्ते किसान, आपकी बुकिंग पक्की हो गई है।",
    }
    defaults.update(overrides)
    return Outbox.objects.create(**defaults)


class TestOutbox:
    def test_created_with_defaults(self):
        row = make_outbox()
        assert row.status == "PENDING"
        assert row.channel == "WHATSAPP"
        assert row.attempts == 0

    def test_phone_format_enforced(self):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            make_outbox(phone="12345")
        assert "outbox_phone_format" in str(excinfo.value)

    def test_dedupe_key_unique_when_set(self):
        make_outbox(dedupe_key="reminder:1:1")
        with pytest.raises(IntegrityError), transaction.atomic():
            make_outbox(dedupe_key="reminder:1:1")

    def test_multiple_null_dedupe_keys_allowed(self):
        make_outbox()
        make_outbox()
        assert Outbox.objects.filter(dedupe_key__isnull=True).count() == 2

    def test_partial_pending_index_exists_with_predicate(self):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT indexdef FROM pg_indexes
                WHERE tablename = 'notifications_outbox' AND indexname = 'outbox_pending_idx'
                """
            )
            row = cursor.fetchone()
        assert row is not None
        assert "WHERE" in row[0] and "PENDING" in row[0]
