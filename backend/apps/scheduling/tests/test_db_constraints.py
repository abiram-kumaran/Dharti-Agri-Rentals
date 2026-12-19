"""T1/T2: database-enforced no-double-booking (docs/08).

The DB-constraint half must pass in P0 (raw ORM inserts bypassing services are rejected).
The service-level race tests are xfail until PA lands ``scheduling.confirm_assignment``.
"""

from __future__ import annotations

import threading
from datetime import timedelta

import pytest
from apps.catalog.models import OperatorUnavailability
from apps.scheduling.models import Assignment, PriorityOverride
from conftest import local_dt, rng
from django.db import IntegrityError, connection, transaction

pytestmark = pytest.mark.django_db


def _assert_rejected_with(name: str, fn) -> None:
    with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
        fn()
    assert name in str(excinfo.value)


class TestAssignmentExclusionConstraints:
    """T2 (DB half): no two active assignments overlap on machine, implement or operator."""

    def test_machine_overlap_rejected_by_db(
        self, assignment_factory, booking_factory, tractor, rotavator, operator_b
    ):
        # First assignment: 06:00-09:00 work => blocked 05:30-09:30.
        assignment_factory(start=local_dt(2026, 12, 22, 6), end=local_dt(2026, 12, 22, 9))
        # Second: 09:00-11:00 on the same tractor, different booking + implement + operator.
        _assert_rejected_with(
            "no_machine_overlap",
            lambda: assignment_factory(
                booking=booking_factory(),
                start=local_dt(2026, 12, 22, 9),
                end=local_dt(2026, 12, 22, 11),
                implement=None,
                operator_=operator_b,
                machine=tractor,
            ),
        )

    def test_one_minute_overlap_rejected_by_db(
        self, assignment_factory, booking_factory, operator_b
    ):
        # blocked 05:30-09:30; second blocked starts 09:29 => overlap of exactly 1 minute.
        assignment_factory(start=local_dt(2026, 12, 22, 6), end=local_dt(2026, 12, 22, 9))
        _assert_rejected_with(
            "no_machine_overlap",
            lambda: assignment_factory(
                booking=booking_factory(),
                start=local_dt(2026, 12, 22, 9, 59),
                end=local_dt(2026, 12, 22, 11, 59),
                implement=None,
                operator_=operator_b,
            ),
        )

    def test_back_to_back_outside_buffers_allowed(
        self, assignment_factory, booking_factory, operator_b
    ):
        # A blocked ends 09:30; B work starts 10:00 => B blocked starts 09:30 => adjacent.
        first = assignment_factory(start=local_dt(2026, 12, 22, 6), end=local_dt(2026, 12, 22, 9))
        second = assignment_factory(
            booking=booking_factory(),
            start=local_dt(2026, 12, 22, 10),
            end=local_dt(2026, 12, 22, 12),
            operator_=operator_b,
        )
        assert Assignment.objects.count() == 2
        assert first.blocked_period.upper == second.blocked_period.lower

    def test_implement_overlap_rejected_by_db(
        self, assignment_factory, booking_factory, tractor_b, operator_b
    ):
        assignment_factory(start=local_dt(2026, 12, 22, 6), end=local_dt(2026, 12, 22, 9))
        # Different tractor + operator, same rotavator.
        _assert_rejected_with(
            "no_implement_overlap",
            lambda: assignment_factory(
                booking=booking_factory(),
                start=local_dt(2026, 12, 22, 8),
                end=local_dt(2026, 12, 22, 10),
                machine=tractor_b,
                operator_=operator_b,
            ),
        )

    def test_operator_overlap_rejected_by_db(
        self, assignment_factory, booking_factory, tractor_b, rotavator
    ):
        # Need a second rotavator to isolate the operator constraint.
        from apps.catalog.models import Machine

        rot2 = Machine.objects.create(
            asset_code="ROT-02", kind="IMPLEMENT", machine_type="ROTAVATOR"
        )
        assignment_factory(start=local_dt(2026, 12, 22, 6), end=local_dt(2026, 12, 22, 9))
        _assert_rejected_with(
            "no_operator_overlap",
            lambda: assignment_factory(
                booking=booking_factory(),
                start=local_dt(2026, 12, 22, 8),
                end=local_dt(2026, 12, 22, 10),
                machine=tractor_b,
                implement=rot2,
            ),
        )

    def test_cancelled_assignment_frees_the_slot(
        self, assignment_factory, booking_factory, operator_b
    ):
        first = assignment_factory(start=local_dt(2026, 12, 22, 6), end=local_dt(2026, 12, 22, 9))
        Assignment.objects.filter(pk=first.pk).update(status="CANCELLED", cancel_reason="WEATHER")
        second = assignment_factory(
            booking=booking_factory(),
            start=local_dt(2026, 12, 22, 8),
            end=local_dt(2026, 12, 22, 10),
            operator_=operator_b,
        )
        assert second.status == "CONFIRMED"

    def test_done_assignment_does_not_block(self, assignment_factory, booking_factory, operator_b):
        first = assignment_factory(start=local_dt(2026, 12, 22, 6), end=local_dt(2026, 12, 22, 9))
        Assignment.objects.filter(pk=first.pk).update(status="DONE")
        assert assignment_factory(
            booking=booking_factory(),
            start=local_dt(2026, 12, 22, 8),
            end=local_dt(2026, 12, 22, 10),
            operator_=operator_b,
        )


class TestAssignmentCheckConstraints:
    def test_machine_must_be_distinct_from_implement(self, assignment_factory, tractor):
        _assert_rejected_with(
            "assignment_machine_distinct_from_implement",
            lambda: assignment_factory(machine=tractor, implement=tractor),
        )

    def test_both_machine_and_implement_null_rejected(self, assignment_factory):
        _assert_rejected_with(
            "assignment_machine_distinct_from_implement",
            lambda: assignment_factory(machine=None, implement=None),
        )

    def test_blocked_period_must_contain_work_period(
        self, booking_factory, tractor, rotavator, operator
    ):
        start = local_dt(2026, 12, 22, 6)
        end = local_dt(2026, 12, 22, 9)
        _assert_rejected_with(
            "assignment_blocked_contains_work",
            lambda: Assignment.objects.create(
                booking=booking_factory(),
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_period=rng(start, end),
                blocked_period=rng(start, start + timedelta(hours=1)),
                status="CONFIRMED",
            ),
        )


class TestBookingAndOverrideChecks:
    def test_booking_window_end_must_be_after_start(self, booking_factory):
        start = local_dt(2026, 12, 22, 6)
        _assert_rejected_with(
            "booking_window_valid",
            lambda: booking_factory(window_start=start, window_end=start),
        )

    def test_booking_priority_tier_range(self, booking_factory):
        _assert_rejected_with(
            "booking_priority_tier_range", lambda: booking_factory(priority_tier=4)
        )

    def test_priority_override_reason_min_10_chars(self, booking_factory, owner):
        booking = booking_factory()
        _assert_rejected_with(
            "priority_override_reason_min10",
            lambda: PriorityOverride.objects.create(
                booking=booking, from_tier=2, to_tier=1, reason="too short", approved_by=owner
            ),
        )

    def test_priority_override_reason_valid_row_saved(self, booking_factory, owner):
        booking = booking_factory()
        override = PriorityOverride.objects.create(
            booking=booking,
            from_tier=2,
            to_tier=1,
            reason="Farmer needs sowing before rain",
            approved_by=owner,
        )
        assert override.pk


class TestOperatorUnavailabilityConstraint:
    def test_overlapping_leave_rejected_by_db(self, operator):
        OperatorUnavailability.objects.create(
            operator=operator,
            period=rng(local_dt(2026, 12, 22, 6), local_dt(2026, 12, 22, 18)),
            reason="gone to sow own fields",
        )
        _assert_rejected_with(
            "no_operator_unavailability_overlap",
            lambda: OperatorUnavailability.objects.create(
                operator=operator,
                period=rng(local_dt(2026, 12, 22, 12), local_dt(2026, 12, 23, 6)),
                reason="overlap attempt",
            ),
        )

    def test_adjacent_leave_allowed(self, operator):
        OperatorUnavailability.objects.create(
            operator=operator,
            period=rng(local_dt(2026, 12, 22, 6), local_dt(2026, 12, 22, 18)),
            reason="day 1",
        )
        row = OperatorUnavailability.objects.create(
            operator=operator,
            period=rng(local_dt(2026, 12, 22, 18), local_dt(2026, 12, 23, 6)),
            reason="day 2",
        )
        assert row.pk


class TestRawSqlInserts:
    """Acceptance: raw SQL overlapping insert is rejected by the database itself."""

    def test_raw_sql_overlapping_assignment_rejected(self, assignment_factory, booking_factory):
        first = assignment_factory(start=local_dt(2026, 12, 22, 6), end=local_dt(2026, 12, 22, 9))
        booking = booking_factory()
        sql = """
            INSERT INTO scheduling_assignment
                (booking_id, machine_id, implement_id, operator_id, work_period, blocked_period,
                 status, cancel_reason, created_at)
            VALUES (%s, %s, NULL, NULL,
                    tstzrange(%s, %s, '[)'), tstzrange(%s, %s, '[)'), 'CONFIRMED', '', now())
        """
        s = local_dt(2026, 12, 22, 9)
        e = local_dt(2026, 12, 22, 11)
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    [
                        booking.pk,
                        first.machine_id,
                        s,
                        e,
                        s - timedelta(minutes=30),
                        e + timedelta(minutes=30),
                    ],
                )
        assert "no_machine_overlap" in str(excinfo.value)


# ---------------------------------------------------------------------------
# T1/T2 service-level half — xfail until PA lands scheduling.confirm_assignment
# ---------------------------------------------------------------------------


@pytest.mark.xfail(reason="T1 service half lands with PA scheduling slice", strict=False)
def test_t1_race_50_threads_exactly_one_winner(
    transactional_db, booking_factory, tractor, rotavator, operator
):
    from apps.scheduling.services import SlotTakenError, confirm_assignment

    booking = booking_factory()
    start = local_dt(2026, 12, 22, 6)
    end = local_dt(2026, 12, 22, 9)
    barrier = threading.Barrier(50)
    results: list[str] = []
    lock = threading.Lock()

    def attempt():
        barrier.wait()
        try:
            confirm_assignment(
                booking=booking,
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=start,
                work_end=end,
            )
            outcome = "ok"
        except SlotTakenError:
            outcome = "slot_taken"
        except NotImplementedError:
            outcome = "not_implemented"
        finally:
            connection.close()
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=attempt) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 1
    assert results.count("slot_taken") == 49


@pytest.mark.xfail(reason="T2 service half lands with PA scheduling slice", strict=False)
def test_t2_service_rejects_operator_on_leave(booking_factory, tractor, rotavator, operator):
    from apps.scheduling.services import confirm_assignment

    booking = booking_factory()
    start = local_dt(2026, 12, 22, 6)
    end = local_dt(2026, 12, 22, 9)
    OperatorUnavailability.objects.create(operator=operator, period=rng(start, end), reason="leave")
    with pytest.raises(Exception) as excinfo:
        confirm_assignment(
            booking=booking,
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=start,
            work_end=end,
        )
    assert getattr(excinfo.value, "extra", {}).get("rule") == "OPERATOR_ON_LEAVE"


@pytest.mark.xfail(reason="T2 service half lands with PA scheduling slice", strict=False)
def test_t2_service_rejects_out_of_service_machine(booking_factory, tractor, rotavator, operator):
    from apps.scheduling.services import confirm_assignment

    tractor.status = "OUT_OF_SERVICE"
    tractor.save(update_fields=["status"])
    booking = booking_factory()
    start = local_dt(2026, 12, 22, 6)
    end = local_dt(2026, 12, 22, 9)
    with pytest.raises(Exception) as excinfo:
        confirm_assignment(
            booking=booking,
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=start,
            work_end=end,
        )
    assert getattr(excinfo.value, "extra", {}).get("rule") == "MACHINE_OUT_OF_SERVICE"
