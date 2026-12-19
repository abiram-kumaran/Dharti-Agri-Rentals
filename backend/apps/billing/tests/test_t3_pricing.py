"""T3 pricing: HOUR rounding + min 1h, ACRE/final area, group-rate precedence/validity,
idle billable/non-billable rules, ROUND_HALF_UP at line level and total = Σ lines."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from apps.billing import selectors, services
from apps.billing.models import Invoice, InvoiceLine
from apps.catalog.models import GroupRate, ServiceType
from apps.common.errors import ValidationFailed
from apps.farmers.models import FarmerGroup, GroupMember
from apps.operations.models import IdleEvent, Job
from apps.scheduling.models import Booking
from django.utils import timezone

pytestmark = pytest.mark.django_db


_SEQ = {"n": 0}


def _dt(year, month, day, hour=6, minute=0):
    return timezone.make_aware(datetime(year, month, day, hour, minute))


def make_job(
    assignment_factory,
    farmer,
    field,
    *,
    service_key=None,
    start_meter="100.00",
    end_meter="102.00",
    recorded_area=None,
    final_area=None,
    started_at=None,
    ended_at=None,
    group=None,
):
    started = started_at or _dt(2026, 12, 15, 6, 0)
    ended = (
        ended_at
        if ended_at is not None
        else (started + timedelta(hours=3) if end_meter != start_meter else None)
    )
    _SEQ["n"] += 1
    slot = _dt(2026, 12, 22, 6, 0) + timedelta(days=_SEQ["n"])
    booking = Booking.objects.create(
        farmer=farmer,
        field=field,
        service_type=ServiceType.objects.get(code=service_key or "TRACTOR_ROTAVATOR"),
        group=group,
        window_start=slot,
        window_end=slot + timedelta(hours=6),
        status="CONFIRMED",
    )
    assignment = assignment_factory(booking=booking, start=slot, end=slot + timedelta(hours=3))
    return Job.objects.create(
        assignment=assignment,
        client_uuid=uuid.uuid4(),
        started_at=started,
        ended_at=ended,
        start_hour_meter=Decimal(start_meter),
        end_hour_meter=Decimal(end_meter) if end_meter is not None else None,
        claimed_area_acres=Decimal("3.00"),
        recorded_area_acres=Decimal(recorded_area) if recorded_area is not None else None,
        final_area_acres=Decimal(final_area) if final_area is not None else None,
    )


def test_hour_rounding_and_minimum(assignment_factory, farmer, field):
    job = make_job(assignment_factory, farmer, field, start_meter="100.00", end_meter="102.60")
    result = services.price_job(job)
    assert result["rate_source"] == "base"
    assert result["rate"] == Decimal("1000.00")
    assert result["primary_quantity"] == Decimal("2.5000")
    assert result["primary_amount"] == Decimal("2500.00")
    assert result["total"] == Decimal("2500.00")

    tiny = make_job(assignment_factory, farmer, field, start_meter="100.00", end_meter="100.30")
    assert services.price_job(tiny)["primary_quantity"] == Decimal("1.0000")
    assert services.price_job(tiny)["total"] == Decimal("1000.00")

    boundary = make_job(
        assignment_factory, farmer, field, start_meter="100.00", end_meter="102.625"
    )
    # 2.625 / 0.25 = 10.5 units -> ROUND_HALF_UP -> 11 units = 2.75 h
    assert services.price_job(boundary)["primary_quantity"] == Decimal("2.7500")
    assert services.price_job(boundary)["total"] == Decimal("2750.00")

    rounded_up = make_job(
        assignment_factory, farmer, field, start_meter="100.00", end_meter="103.13"
    )
    assert services.price_job(rounded_up)["primary_quantity"] == Decimal("3.2500")


def test_round_half_up_line_amount(assignment_factory, farmer, field, service_types):
    group = FarmerGroup.objects.create(name="Sanwer Sarpanch Group")
    GroupMember.objects.create(group=group, farmer=farmer)
    GroupRate.objects.create(
        group=group,
        service_type=service_types["TRACTOR_ROTAVATOR"],
        rate=Decimal("333.30"),
        valid_from=date(2026, 12, 1),
    )
    job = make_job(assignment_factory, farmer, field, start_meter="100.00", end_meter="101.25")
    result = services.price_job(job)
    assert result["rate_source"] == "group"
    assert result["rate"] == Decimal("333.30")
    # 1.25 × 333.30 = 416.625 -> ROUND_HALF_UP -> 416.63 (not banker's 416.62)
    assert result["primary_amount"] == Decimal("416.63")
    assert result["total"] == Decimal("416.63")


def test_group_rate_precedence_and_validity_dates(assignment_factory, farmer, field, service_types):
    service = service_types["TRACTOR_ROTAVATOR"]
    group = FarmerGroup.objects.create(name="Sanwer Sarpanch Group")
    GroupMember.objects.create(group=group, farmer=farmer)
    GroupRate.objects.create(
        group=group,
        service_type=service,
        rate=Decimal("850.00"),
        valid_from=date(2026, 12, 1),
        valid_to=date(2026, 12, 31),
    )
    GroupRate.objects.create(
        group=group,
        service_type=service,
        rate=Decimal("800.00"),
        valid_from=date(2026, 12, 20),
        valid_to=date(2026, 12, 31),
    )

    assert selectors.resolve_rate(farmer, service, date(2026, 12, 15)) == (
        Decimal("850.00"),
        "group",
    )
    # Inclusive boundaries.
    assert selectors.resolve_rate(farmer, service, date(2026, 12, 1))[1] == "group"
    assert selectors.resolve_rate(farmer, service, date(2026, 12, 31))[1] == "group"
    # Outside validity window -> base rate.
    assert selectors.resolve_rate(farmer, service, date(2026, 11, 30)) == (
        Decimal("1000.00"),
        "base",
    )
    assert selectors.resolve_rate(farmer, service, date(2027, 1, 5)) == (
        Decimal("1000.00"),
        "base",
    )
    # Latest valid_from wins when windows overlap.
    assert selectors.resolve_rate(farmer, service, date(2026, 12, 22)) == (
        Decimal("800.00"),
        "group",
    )

    job = make_job(
        assignment_factory,
        farmer,
        field,
        start_meter="100.00",
        end_meter="102.00",
        started_at=_dt(2026, 12, 15, 6, 0),
        ended_at=_dt(2026, 12, 15, 9, 0),
    )
    priced = services.price_job(job)
    assert priced["rate_source"] == "group"
    assert priced["rate"] == Decimal("850.00")
    assert priced["total"] == Decimal("1700.00")

    outside = make_job(
        assignment_factory,
        farmer,
        field,
        start_meter="100.00",
        end_meter="102.00",
        started_at=_dt(2027, 1, 5, 6, 0),
        ended_at=_dt(2027, 1, 5, 9, 0),
    )
    assert services.price_job(outside)["rate_source"] == "base"
    assert services.price_job(outside)["total"] == Decimal("2000.00")


def test_acre_pricing_and_final_area_precedence(assignment_factory, farmer, field):
    job = make_job(
        assignment_factory,
        farmer,
        field,
        service_key="SEED_DRILL",
        end_meter=None,
        recorded_area=Decimal("3.25"),
    )
    result = services.price_job(job)
    assert result["pricing_unit"] == "ACRE"
    assert result["primary_quantity"] == Decimal("3.2500")
    assert result["primary_unit"] == "ACRE"
    assert result["rate"] == Decimal("900.00")
    assert result["total"] == Decimal("2925.00")

    # Dispute resolution final_area_acres overrides recorded area.
    job.final_area_acres = Decimal("3.00")
    job.save(update_fields=["final_area_acres"])
    resolved = services.price_job(job)
    assert resolved["primary_quantity"] == Decimal("3.0000")
    assert resolved["total"] == Decimal("2700.00")

    # Explicit argument wins (used by resolve previews).
    override = services.price_job(job, final_area_acres=Decimal("2.50"))
    assert override["total"] == Decimal("2250.00")

    missing = make_job(
        assignment_factory,
        farmer,
        field,
        service_key="SEED_DRILL",
        end_meter=None,
        recorded_area=None,
    )
    with pytest.raises(ValidationFailed) as excinfo:
        services.price_job(missing)
    assert "recorded_area_acres" in excinfo.value.fields

    combine = make_job(
        assignment_factory,
        farmer,
        field,
        service_key="COMBINE",
        end_meter=None,
        recorded_area=Decimal("4.00"),
    )
    assert services.price_job(combine)["total"] == Decimal("8000.00")


def test_idle_billable_and_non_billable_rules(assignment_factory, farmer, field, owner):
    job = make_job(assignment_factory, farmer, field, start_meter="100.00", end_meter="103.00")
    # STUCK_IN_SOIL with billable=NULL defaults to non-billable: 60 min -> 2.0 h.
    IdleEvent.objects.create(job=job, client_uuid=uuid.uuid4(), minutes=60, reason="STUCK_IN_SOIL")
    result = services.price_job(job)
    assert result["primary_quantity"] == Decimal("2.0000")
    assert result["primary_amount"] == Decimal("2000.00")
    assert result["total_idle_minutes"] == 60
    assert result["non_billable_idle_minutes"] == 60
    # Transparency line at ₹0 and total = Σ lines.
    assert len(result["lines"]) == 2
    idle_line = result["lines"][1]
    assert idle_line["amount"] == Decimal("0.00")
    assert idle_line["rate"] == Decimal("0.00")
    assert result["total"] == sum(line["amount"] for line in result["lines"])

    # Mix: WEATHER(60) + BREAKDOWN(30) non-billable by default; FARMER_DELAY(30) billable.
    mixed = make_job(assignment_factory, farmer, field, start_meter="200.00", end_meter="203.00")
    IdleEvent.objects.create(job=mixed, client_uuid=uuid.uuid4(), minutes=60, reason="WEATHER")
    IdleEvent.objects.create(job=mixed, client_uuid=uuid.uuid4(), minutes=30, reason="BREAKDOWN")
    IdleEvent.objects.create(job=mixed, client_uuid=uuid.uuid4(), minutes=30, reason="FARMER_DELAY")
    mixed_result = services.price_job(mixed)
    assert mixed_result["non_billable_idle_minutes"] == 90
    assert mixed_result["primary_quantity"] == Decimal("1.5000")
    assert mixed_result["total"] == Decimal("1500.00")

    # Staff overrides: make stuck billable, farmer delay non-billable.
    IdleEvent.objects.filter(job=job).update(billable=True, decided_by=owner, note="Ignored")
    stuck_billable = services.price_job(job)
    assert stuck_billable["non_billable_idle_minutes"] == 0
    assert stuck_billable["primary_quantity"] == Decimal("3.0000")

    IdleEvent.objects.filter(job=mixed, reason="FARMER_DELAY").update(
        billable=False, decided_by=owner, note="Waited for farmer"
    )
    mixed_override = services.price_job(mixed)
    assert mixed_override["non_billable_idle_minutes"] == 120
    assert mixed_override["primary_quantity"] == Decimal("1.0000")

    # Non-billable idle larger than meter delta never bills below the minimum.
    tiny = make_job(assignment_factory, farmer, field, start_meter="300.00", end_meter="300.50")
    IdleEvent.objects.create(job=tiny, client_uuid=uuid.uuid4(), minutes=120, reason="BREAKDOWN")
    assert services.price_job(tiny)["primary_quantity"] == Decimal("1.0000")
    assert services.price_job(tiny)["total"] == Decimal("1000.00")


def test_flat_day_pricing_falls_back_to_single_flat_quantity(assignment_factory, farmer, field):
    job = make_job(
        assignment_factory,
        farmer,
        field,
        service_key="SMALL_TOOL",
        end_meter=None,
        recorded_area=None,
    )
    result = services.price_job(job)
    assert result["primary_quantity"] == Decimal("1.0000")
    assert result["primary_unit"] == "FLAT"
    assert result["total"] == Decimal("300.00")


def test_invoice_creation_uses_pricing_due_date_and_sequence(
    assignment_factory, farmer, field, owner
):
    job = make_job(assignment_factory, farmer, field, start_meter="100.00", end_meter="103.00")
    invoice = services.create_invoice_for_job(job, actor=owner, issue_date=date(2026, 12, 19))
    assert invoice.invoice_no.startswith("DAR-2026-")
    assert len(invoice.invoice_no) == len("DAR-2026-000001")
    assert invoice.due_date == date(2027, 1, 18)  # issue + INVOICE_DUE_DAYS (30)
    assert invoice.total == Decimal("3000.00")
    lines = list(InvoiceLine.objects.filter(invoice=invoice))
    assert len(lines) == 1
    assert lines[0].unit == InvoiceLine.Unit.HOUR
    assert lines[0].quantity == Decimal("3.0000")
    assert invoice.total == sum((line.amount for line in lines), Decimal("0.00"))
    # Replay returns the same single invoice.
    assert services.create_invoice_for_job(job, actor=owner).pk == invoice.pk
    assert Invoice.objects.filter(job=job).count() == 1

    second_job = make_job(
        assignment_factory, farmer, field, start_meter="500.00", end_meter="502.00"
    )
    second = services.create_invoice_for_job(second_job, actor=owner, issue_date=date(2026, 12, 19))
    assert int(second.invoice_no[-6:]) == int(invoice.invoice_no[-6:]) + 1

    with pytest.raises(ValidationFailed) as excinfo:
        services.create_invoice_for_job(
            make_job(assignment_factory, farmer, field, start_meter="700.00", end_meter="701.00"),
            actor=owner,
            issue_date=date(2026, 12, 19),
            due_date=date(2026, 12, 1),
        )
    assert "due_date" in excinfo.value.fields
