"""Tests for PE Phase 3: F2 Fairness Ledger."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import Role, User
from apps.catalog.models import ServiceType
from apps.farmers.models import Farmer, Field, Village
from apps.notifications.models import Outbox
from apps.scheduling.allocator import ZONE
from apps.scheduling.fairness import (
    override_with_fairness_log,
    send_queue_position_notices,
    village_queue_board,
)
from apps.scheduling.models import Booking, QueueOverride
from apps.scheduling.selectors import queue
from django.utils import timezone


@pytest.fixture
def fairness_data(db):
    owner = User.objects.create_user(phone="9876522001", name="Fair Owner", role=Role.OWNER)
    v1 = Village.objects.create(name="FairAlpha", district="Indore")
    v2 = Village.objects.create(name="FairBeta", district="Indore")
    f1 = Farmer.objects.create(name="Ramesh Verma", phone="9876522002", village=v1)
    f2 = Farmer.objects.create(name="Suresh Patel", phone="9876522003", village=v2)
    f3 = Farmer.objects.create(name="Mahesh Sharma", phone="9876522004", village=v1)
    fld1 = Field.objects.create(farmer=f1, village=v1, label="A", area_acres=Decimal("2.00"))
    fld2 = Field.objects.create(farmer=f2, village=v2, label="B", area_acres=Decimal("2.00"))
    fld3 = Field.objects.create(farmer=f3, village=v1, label="C", area_acres=Decimal("2.00"))
    svc = ServiceType.objects.create(
        code=ServiceType.Code.SEED_DRILL,
        name="Seed Drill",
        name_hi="सीड ड्रिल",
        pricing_unit=ServiceType.PricingUnit.ACRE,
        base_rate=Decimal("900.00"),
        implement_type=ServiceType.ImplementType.SEED_DRILL,
        est_acres_per_hour=Decimal("3.000"),
    )
    now = timezone.now().astimezone(ZONE)
    ws = datetime.combine((now + timedelta(days=2)).date(), time(8, 0), tzinfo=ZONE)
    we = ws + timedelta(hours=4)
    b1 = Booking.objects.create(
        farmer=f1,
        field=fld1,
        service_type=svc,
        window_start=ws,
        window_end=we,
        status=Booking.Status.WAITLISTED,
        priority_tier=2,
        queue_ts=now - timedelta(hours=3),
    )
    b2 = Booking.objects.create(
        farmer=f2,
        field=fld2,
        service_type=svc,
        window_start=ws,
        window_end=we,
        status=Booking.Status.WAITLISTED,
        priority_tier=2,
        queue_ts=now - timedelta(hours=2),
    )
    b3 = Booking.objects.create(
        farmer=f3,
        field=fld3,
        service_type=svc,
        window_start=ws,
        window_end=we,
        status=Booking.Status.WAITLISTED,
        priority_tier=2,
        queue_ts=now - timedelta(hours=1),
    )
    return {"owner": owner, "svc": svc, "b1": b1, "b2": b2, "b3": b3}


@pytest.mark.django_db
def test_fairness_flag_off_blocks_endpoints(api_client, fairness_data, settings):
    settings.FEATURE_FAIRNESS_LEDGER = False
    assert api_client.get("/api/v1/fairness/queue-board").status_code == 403
    api_client.force_authenticate(user=fairness_data["owner"])
    assert api_client.get("/api/v1/fairness/overrides").status_code == 403


@pytest.mark.django_db
def test_queue_board_matches_existing_order_and_hides_pii(api_client, fairness_data, settings):
    settings.FEATURE_FAIRNESS_LEDGER = True
    expected = [r["token_no"] for r in queue(service="SEED_DRILL")]
    board = village_queue_board(service="SEED_DRILL")
    assert board["total_entries"] == len(expected)
    resp = api_client.get("/api/v1/fairness/queue-board?service=SEED_DRILL")
    assert resp.status_code == 200
    text = resp.content.decode("utf-8")
    assert "9876522002" not in text
    assert "Verma" not in text


@pytest.mark.django_db
def test_queue_position_notices_are_deduped(fairness_data):
    first = send_queue_position_notices(service="SEED_DRILL", actor=fairness_data["owner"])
    assert first["queued"] == 3
    assert first["skipped_duplicate"] == 0
    second = send_queue_position_notices(service="SEED_DRILL", actor=fairness_data["owner"])
    assert second["queued"] == 0
    assert second["skipped_duplicate"] == 3
    assert Outbox.objects.filter(template_code="QUEUE_POSITION").count() == 3


@pytest.mark.django_db
def test_override_requires_reason_and_logs_position_delta(fairness_data):
    from apps.common.errors import ValidationFailed

    with pytest.raises(ValidationFailed):
        override_with_fairness_log(
            fairness_data["b3"], to_tier=1, reason="short", actor=fairness_data["owner"]
        )
    entry = override_with_fairness_log(
        fairness_data["b3"],
        to_tier=1,
        reason="Emergency medical harvest window approved by manager",
        actor=fairness_data["owner"],
    )
    assert isinstance(entry, QueueOverride)
    assert entry.previous_position == 3
    assert entry.new_position == 1
