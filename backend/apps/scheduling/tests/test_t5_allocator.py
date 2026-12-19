"""T5: deterministic fair allocator, travel/buffer gaps, leave, rain hold (docs/04 §4.3-4.5)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import AuditLog
from apps.catalog.models import Machine, Operator, OperatorUnavailability
from apps.notifications.models import Outbox
from apps.scheduling import services as scheduling
from apps.scheduling.allocator import workday_bounds
from apps.scheduling.models import Assignment, Booking
from conftest import rng
from django.utils import timezone

pytestmark = pytest.mark.django_db


def future_day(days: int = 3):
    return timezone.localdate() + timedelta(days=days)


def _make_fleet(village, *, tractors=8, drills=8, operators=10):
    tractor_rows = [
        Machine.objects.create(
            asset_code=f"TRC-{i:02d}",
            kind="POWER_UNIT",
            machine_type="TRACTOR",
            engine_hours="100.00",
            service_interval_hours="250.00",
            last_service_hours="0.00",
            home_village=village,
        )
        for i in range(1, tractors + 1)
    ]
    drill_rows = [
        Machine.objects.create(
            asset_code=f"DRL-{i:02d}",
            kind="IMPLEMENT",
            machine_type="SEED_DRILL",
            home_village=village,
        )
        for i in range(1, drills + 1)
    ]
    operator_rows = [
        Operator.objects.create(
            name=f"Operator {i:02d}", hourly_wage="150.00", home_village=village
        )
        for i in range(1, operators + 1)
    ]
    return tractor_rows, drill_rows, operator_rows


def _booking(farmer, field, service_type, start, end, *, est_hours="1.00", **extra):
    defaults = {
        "farmer": farmer,
        "field": field,
        "service_type": service_type,
        "window_start": start,
        "window_end": end,
        "est_acres": Decimal("3.00"),
        "est_hours": Decimal(str(est_hours)),
        "status": Booking.Status.REQUESTED,
    }
    defaults.update(extra)
    return Booking.objects.create(**defaults)


class TestRainWeekAllocator:
    """Seeded 'rain week': 20 SEED_DRILL bookings vs 8 tractors, 2 operators on leave."""

    def test_20_bookings_vs_8_tractors_deterministic_and_leave_respected(
        self, service_types, farmer, field, village
    ):
        day = future_day()
        start, end = workday_bounds(day)
        _, _, operators = _make_fleet(village)
        on_leave = operators[-2:]
        for operator in on_leave:
            OperatorUnavailability.objects.create(
                operator=operator,
                period=rng(start - timedelta(hours=1), end + timedelta(hours=1)),
                reason="Diwali leave",
            )
        base = timezone.now()
        bookings = [
            _booking(
                farmer,
                field,
                service_types["SEED_DRILL"],
                start,
                end,
                queue_ts=base + timedelta(seconds=i),
                notes=f"rain-week booking {i}",
            )
            for i in range(20)
        ]
        result = scheduling.run_allocator(service_type="SEED_DRILL")
        assert result == {"considered": 20, "confirmed": 20, "waitlisted": 0}
        assignments = list(
            Assignment.objects.filter(status="CONFIRMED").select_related(
                "machine", "implement", "operator", "booking"
            )
        )
        assert len(assignments) == 20
        assert len({a.booking_id for a in assignments}) == 20
        leave_ids = {o.pk for o in on_leave}
        for assignment in assignments:
            assert assignment.operator_id not in leave_ids
            assert assignment.machine.machine_type == "TRACTOR"
            assert assignment.implement.machine_type == "SEED_DRILL"
            assert start <= assignment.work_period.lower < assignment.work_period.upper <= end

        # No two jobs on the same machine share a padded blocked period.
        by_machine: dict[int, list[tuple]] = {}
        for a in assignments:
            by_machine.setdefault(a.machine_id, []).append(
                (a.blocked_period.lower, a.blocked_period.upper)
            )
        for intervals in by_machine.values():
            ordered = sorted(intervals)
            for (_, prev_end), (next_start, _) in zip(ordered, ordered[1:], strict=False):
                assert prev_end <= next_start

        snapshot = {
            a.booking_id: (
                a.machine.asset_code,
                a.implement.asset_code,
                a.operator.name,
                a.work_period.lower,
                a.work_period.upper,
            )
            for a in assignments
        }

        # Determinism: cancel all assignments, put bookings back in the queue (same queue_ts),
        # rerun — the exact same bundles and times must come back.
        queue_times = {b.pk: b.queue_ts for b in bookings}
        Assignment.objects.filter(status="CONFIRMED").update(status="CANCELLED")
        Booking.objects.filter(pk__in=queue_times).update(status=Booking.Status.WAITLISTED)
        rerun = scheduling.run_allocator(service_type="SEED_DRILL")
        assert rerun == {"considered": 20, "confirmed": 20, "waitlisted": 0}
        second = {
            a.booking_id: (
                a.machine.asset_code,
                a.implement.asset_code,
                a.operator.name,
                a.work_period.lower,
                a.work_period.upper,
            )
            for a in Assignment.objects.filter(status="CONFIRMED").select_related(
                "machine", "implement", "operator"
            )
        }
        assert second == snapshot
        for booking in Booking.objects.filter(pk__in=queue_times):
            assert booking.queue_ts == queue_times[booking.pk]

    def test_fair_order_tier_then_queue_ts_with_eta(
        self, manager, service_types, farmer, field, village
    ):
        day = future_day()
        start, _ = workday_bounds(day)
        _make_fleet(village, tractors=1, drills=1, operators=1)
        base = timezone.now()
        earlier_low = _booking(
            farmer,
            field,
            service_types["SEED_DRILL"],
            start,
            start + timedelta(hours=2),
            priority_tier=2,
            queue_ts=base,
        )
        later_high = _booking(
            farmer,
            field,
            service_types["SEED_DRILL"],
            start,
            start + timedelta(hours=2),
            priority_tier=1,
            queue_ts=base + timedelta(seconds=30),
        )
        scheduling.run_allocator(service_type="SEED_DRILL")
        later_high.refresh_from_db()
        earlier_low.refresh_from_db()
        assert later_high.status == Booking.Status.CONFIRMED
        assert earlier_low.status == Booking.Status.WAITLISTED
        assert earlier_low.estimated_start is not None
        assert earlier_low.estimated_start > start
        # Priority override (OWNER/MANAGER, reason >= 10) moves tier and is publicly logged.
        override = scheduling.set_priority(
            earlier_low, to_tier=1, reason="Farmer needs sowing before rain", actor=manager
        )
        assert override.from_tier == 2
        assert override.to_tier == 1
        earlier_low.refresh_from_db()
        assert earlier_low.priority_tier == 1

    def test_waitlisted_is_idempotent_and_has_eta(self, service_types, farmer, field, village):
        day = future_day()
        start, _ = workday_bounds(day)
        _make_fleet(village, tractors=1, drills=1, operators=1)
        base = timezone.now()
        bookings = [
            _booking(
                farmer,
                field,
                service_types["SEED_DRILL"],
                start,
                start + timedelta(hours=1),
                queue_ts=base + timedelta(seconds=i),
            )
            for i in range(5)
        ]
        first = scheduling.run_allocator(service_type="SEED_DRILL")
        assert first == {"considered": 5, "confirmed": 1, "waitlisted": 4}
        rows = list(Booking.objects.filter(pk__in=[b.pk for b in bookings]).order_by("queue_ts"))
        assert rows[0].status == Booking.Status.CONFIRMED
        waitlisted = rows[1:]
        assert all(b.status == Booking.Status.WAITLISTED for b in waitlisted)
        assert all(b.estimated_start is not None for b in waitlisted)
        assert all(b.queue_ts == bookings[i + 1].queue_ts for i, b in enumerate(waitlisted))
        assignments_before = Assignment.objects.filter(status="CONFIRMED").count()
        second = scheduling.run_allocator(service_type="SEED_DRILL")
        assert second["confirmed"] == 0
        assert second["waitlisted"] == 4
        assert Assignment.objects.filter(status="CONFIRMED").count() == assignments_before

    def test_waitlisted_eta_is_unknown_when_no_bundle_exists(
        self, service_types, farmer, field, village
    ):
        day = future_day()
        start, end = workday_bounds(day)
        # No seed drills -> no feasible bundle at all -> WAITLISTED with null ETA.
        _make_fleet(village, tractors=1, drills=0, operators=1)
        booking = _booking(farmer, field, service_types["SEED_DRILL"], start, end)
        result = scheduling.run_allocator(service_type="SEED_DRILL")
        assert result == {"considered": 1, "confirmed": 0, "waitlisted": 1}
        booking.refresh_from_db()
        assert booking.status == Booking.Status.WAITLISTED
        assert booking.estimated_start is None


class TestWeatherHold:
    def test_rain_hold_cancels_replans_next_day_keeps_queue_ts_and_notifies(
        self, manager, service_types, farmer, field, village
    ):
        day = future_day()
        next_day = day + timedelta(days=1)
        day_start, day_end = workday_bounds(day)
        _, next_end = workday_bounds(next_day)
        _make_fleet(village, tractors=1, drills=1, operators=1)
        base = timezone.now()
        first = _booking(
            farmer,
            field,
            service_types["SEED_DRILL"],
            day_start,
            next_end,
            est_hours="2.00",
            queue_ts=base,
        )
        second = _booking(
            farmer,
            field,
            service_types["SEED_DRILL"],
            day_start,
            next_end,
            est_hours="2.00",
            queue_ts=base + timedelta(seconds=5),
        )
        scheduling.run_allocator(service_type="SEED_DRILL")
        queue_times = {first.pk: first.queue_ts, second.pk: second.queue_ts}
        original_assignments = list(Assignment.objects.filter(status="CONFIRMED").order_by("id"))
        assert len(original_assignments) == 2
        assert all(a.work_period.lower.date() == day for a in original_assignments)

        result = scheduling.apply_weather_hold(
            date_from=day.isoformat(),
            date_to=day.isoformat(),
            reason="Heavy unseasonal rain",
            actor=manager,
        )
        assert result["cancelled_assignments"] == 2
        for old in original_assignments:
            old.refresh_from_db()
            assert old.status == Assignment.Status.CANCELLED
            assert old.cancel_reason == "WEATHER"

        active = list(Assignment.objects.filter(status="CONFIRMED").select_related("booking"))
        assert len(active) == 2
        assert all(a.work_period.lower.date() == next_day for a in active)
        for booking in Booking.objects.filter(pk__in=queue_times):
            assert booking.queue_ts == queue_times[booking.pk]
            assert booking.status == Booking.Status.CONFIRMED
            assert booking.window_start >= day_end

        outbox = list(
            Outbox.objects.filter(template_code="RAIN_RESCHEDULED").order_by("message_id")
        )
        assert len(outbox) == 2
        for row in outbox:
            assert "{" not in row.rendered_text and "}" not in row.rendered_text
            assert "बारिश" in row.rendered_text
        assert AuditLog.objects.filter(entity="weather_hold", action="WEATHER_HOLD").exists()

    def test_rain_hold_is_scoped_to_villages(
        self, manager, service_types, farmer, field, village, village_b
    ):
        from apps.farmers.models import Field

        day = future_day()
        start, end = workday_bounds(day)
        _make_fleet(village, tractors=2, drills=2, operators=2)
        field_b = Field.objects.create(
            farmer=farmer,
            village=village_b,
            label="Mhow field",
            area_acres="3.00",
            entered_value="3",
            entered_unit="ACRE",
            factor_used="1.000000",
        )
        b1 = _booking(farmer, field, service_types["SEED_DRILL"], start, end)
        b2 = _booking(
            farmer,
            field_b,
            service_types["SEED_DRILL"],
            start,
            end,
            queue_ts=timezone.now() + timedelta(seconds=1),
        )
        scheduling.run_allocator(service_type="SEED_DRILL")
        result = scheduling.apply_weather_hold(
            date_from=day.isoformat(),
            date_to=day.isoformat(),
            reason="Rain only in Sanwer",
            village_ids=[village.pk],
            actor=manager,
        )
        assert result["cancelled_assignments"] == 1
        active = list(
            Assignment.objects.filter(status="CONFIRMED").select_related("booking", "machine")
        )
        assert len(active) == 2
        b2_active = [a for a in active if a.booking_id == b2.pk]
        b1_active = [a for a in active if a.booking_id == b1.pk]
        assert len(b2_active) == 1 and b2_active[0].work_period.lower.date() == day
        assert len(b1_active) == 1 and b1_active[0].work_period.lower.date() == day + timedelta(
            days=1
        )
        b1.refresh_from_db()
        b2.refresh_from_db()
        assert b2.status == Booking.Status.CONFIRMED
        assert b1.window_start >= end
        # Only the affected Sanwer booking got a rain message.
        assert Outbox.objects.filter(template_code="RAIN_RESCHEDULED").count() == 1
