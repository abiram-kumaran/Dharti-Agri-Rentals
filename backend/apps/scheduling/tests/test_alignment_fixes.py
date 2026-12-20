"""Tests for PS alignment fixes: schedule defaults, travel time, village_id alias."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from apps.accounts.models import User
from apps.catalog.models import Machine, Operator, ServiceType
from apps.farmers.models import Farmer, Field, Village
from apps.scheduling.models import Assignment, Booking
from django.utils import timezone
from psycopg.types.range import Range
from rest_framework.test import APIClient


@pytest.fixture
def owner(db):
    return User.objects.filter(role="OWNER").first() or User.objects.create(
        phone="9100000000", name="Owner Test", role="OWNER"
    )


@pytest.fixture
def manager(db):
    return User.objects.filter(role="MANAGER").first() or User.objects.create(
        phone="9100000011", name="Manager Test", role="MANAGER"
    )


@pytest.fixture
def village(db):
    return Village.objects.first()


@pytest.fixture
def farmer(db, village):
    return Farmer.objects.first()


@pytest.fixture
def field(db, farmer):
    if farmer:
        return Field.objects.filter(farmer=farmer).first()
    return Field.objects.first()


@pytest.fixture
def service(db):
    return ServiceType.objects.first()


@pytest.fixture
def machine(db):
    # Always use existing machine if available; tests depend on seed data
    return Machine.objects.filter(kind="POWER_UNIT").first()


@pytest.fixture
def operator(db):
    # Always use existing operator if available; tests depend on seed data
    return Operator.objects.first()


@pytest.mark.django_db
def test_schedule_defaults_to_current_week(owner):
    """Test GET /api/v1/schedule without from/to defaults to current week."""
    client = APIClient()
    client.force_authenticate(user=owner)

    # Call without from/to params
    resp = client.get("/api/v1/schedule")
    assert resp.status_code == 200
    data = resp.json()

    # Verify we got dates back
    assert "from" in data
    assert "to" in data

    # Parse dates
    from_dt = datetime.fromisoformat(data["from"])
    to_dt = datetime.fromisoformat(data["to"])

    # Verify it's roughly a 7-day range
    delta = (to_dt - from_dt).total_seconds()
    assert 6.5 * 24 * 3600 <= delta <= 7.5 * 24 * 3600  # 6.5 to 7.5 days


@pytest.mark.django_db
def test_schedule_includes_travel_time(owner, farmer, field, service, machine, operator):
    """Test that /api/v1/schedule response includes travel_time_minutes."""
    if not machine or not operator:
        pytest.skip("Test requires seeded data (machine and operator)")

    client = APIClient()
    client.force_authenticate(user=owner)

    # Create a booking and assignment with known travel buffer
    now = timezone.now()
    work_start = now + timedelta(hours=2)
    work_end = work_start + timedelta(hours=3)
    blocked_start = work_start - timedelta(minutes=30)
    blocked_end = work_end + timedelta(minutes=30)

    booking = Booking.objects.create(
        farmer=farmer,
        field=field,
        service_type=service,
        window_start=work_start,
        window_end=work_end,
        est_acres=5.0,
        est_hours=3.0,
        source="CALL",
        status="CONFIRMED",
        created_by=owner,
    )

    # Assignment needs machine (not implement for this test)
    assignment = Assignment.objects.create(
        booking=booking,
        machine=machine,
        implement=None,
        operator=operator,
        work_period=Range(work_start, work_end, bounds="[)"),
        blocked_period=Range(blocked_start, blocked_end, bounds="[)"),
        status="CONFIRMED",
        created_by=owner,
    )

    # Query schedule
    from_param = now.isoformat()
    to_param = (now + timedelta(days=1)).isoformat()
    resp = client.get(f"/api/v1/schedule?from={from_param}&to={to_param}")
    assert resp.status_code == 200

    data = resp.json()
    assert "assignments" in data
    assert len(data["assignments"]) > 0

    # Find our assignment
    our_assignment = next((a for a in data["assignments"] if a["id"] == assignment.id), None)
    assert our_assignment is not None

    # Verify travel_time_minutes exists and is correct (30 + 30 = 60 minutes)
    assert "travel_time_minutes" in our_assignment
    assert our_assignment["travel_time_minutes"] == 60


@pytest.mark.django_db
def test_availability_accepts_village_id_param(owner, village, service):
    """Test that /api/v1/availability accepts both ?village=N and ?village_id=N."""
    if not village or not service:
        pytest.skip("Test requires seeded data (village and service)")

    client = APIClient()
    client.force_authenticate(user=owner)

    now = timezone.now()
    from_dt = (now + timedelta(days=1)).isoformat()
    to_dt = (now + timedelta(days=2)).isoformat()

    # Test with ?village=N
    resp1 = client.get(
        f"/api/v1/availability?service={service.code}&from={from_dt}&to={to_dt}&village={village.id}"
    )
    assert resp1.status_code == 200
    data1 = resp1.json()

    # Test with ?village_id=N (alias)
    resp2 = client.get(
        f"/api/v1/availability?service={service.code}&from={from_dt}&to={to_dt}&village_id={village.id}"
    )
    assert resp2.status_code == 200
    data2 = resp2.json()

    # Both should return same data
    assert data1 == data2
