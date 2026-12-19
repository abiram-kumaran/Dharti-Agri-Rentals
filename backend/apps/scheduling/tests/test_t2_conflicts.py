"""T2: overlap boundaries and service-level conflict checks (docs/04 §4.2, §4.4)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from apps.catalog.models import Machine, Operator, OperatorUnavailability
from apps.common.errors import BusinessRuleError, SlotTakenError
from apps.farmers.models import TravelTime
from apps.scheduling import services as scheduling
from apps.scheduling.allocator import workday_bounds
from apps.scheduling.models import Assignment, Booking
from conftest import rng
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def future_day():
    return timezone.localdate() + timedelta(days=3)


@pytest.fixture
def day_start():
    return workday_bounds(future_day())[0]


@pytest.fixture
def staff_client(manager):
    client = APIClient()
    client.force_authenticate(user=manager)
    return client


def _rule(exc: BusinessRuleError) -> str:
    return exc.extra.get("rule")


def _second_compact_land(farmer, village, label="Second field", acres="3.00"):
    from apps.farmers.models import Field

    return Field.objects.create(
        farmer=farmer,
        village=village,
        label=label,
        area_acres=acres,
        entered_value=acres,
        entered_unit="ACRE",
        factor_used=Decimal("1.000000"),
    )


class TestOverlapBoundaries:
    def test_back_to_back_outside_buffers_allowed(
        self, day_start, booking_factory, tractor, rotavator, operator
    ):
        first = scheduling.confirm_assignment(
            booking=booking_factory(),
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=day_start,
            work_end=day_start + timedelta(hours=3),
        )
        # First blocked 05:30-09:30; second work 10:00-12:00 -> blocked 09:30-12:30 (adjacent).
        second = scheduling.confirm_assignment(
            booking=booking_factory(),
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=day_start + timedelta(hours=4),
            work_end=day_start + timedelta(hours=6),
        )
        assert first.status == Assignment.Status.CONFIRMED
        assert second.blocked_period.lower == first.blocked_period.upper

    def test_one_minute_overlap_is_slot_taken(
        self, day_start, booking_factory, tractor, rotavator, operator
    ):
        scheduling.confirm_assignment(
            booking=booking_factory(),
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=day_start,
            work_end=day_start + timedelta(hours=3),
        )
        # 09:59 work -> blocked 09:29 overlaps first blocked ending 09:30 by 1 minute.
        with pytest.raises(SlotTakenError) as excinfo:
            scheduling.confirm_assignment(
                booking=booking_factory(),
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=day_start + timedelta(hours=3, minutes=59),
                work_end=day_start + timedelta(hours=5, minutes=59),
            )
        assert isinstance(excinfo.value.extra.get("alternatives"), list)

    def test_implement_double_use_rejected(
        self,
        day_start,
        booking_factory,
        tractor,
        tractor_b,
        rotavator,
        operator_b,
    ):
        scheduling.confirm_assignment(
            booking=booking_factory(),
            machine=tractor,
            implement=rotavator,
            operator=operator_b,
            work_start=day_start,
            work_end=day_start + timedelta(hours=3),
        )
        with pytest.raises(SlotTakenError):
            scheduling.confirm_assignment(
                booking=booking_factory(),
                machine=tractor_b,
                implement=rotavator,
                operator=operator_b,
                work_start=day_start + timedelta(hours=2),
                work_end=day_start + timedelta(hours=4),
            )

    def test_operator_double_use_rejected(
        self,
        day_start,
        booking_factory,
        tractor,
        tractor_b,
        rotavator,
        operator,
    ):
        rot2 = Machine.objects.create(
            asset_code="ROT-02", kind="IMPLEMENT", machine_type="ROTAVATOR"
        )
        scheduling.confirm_assignment(
            booking=booking_factory(),
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=day_start,
            work_end=day_start + timedelta(hours=3),
        )
        with pytest.raises(SlotTakenError):
            scheduling.confirm_assignment(
                booking=booking_factory(),
                machine=tractor_b,
                implement=rot2,
                operator=operator,
                work_start=day_start + timedelta(hours=2),
                work_end=day_start + timedelta(hours=4),
            )


class TestServiceRuleChecks:
    def test_operator_on_leave_rule(self, day_start, booking_factory, tractor, rotavator, operator):
        OperatorUnavailability.objects.create(
            operator=operator,
            period=rng(day_start + timedelta(hours=1), day_start + timedelta(hours=5)),
            reason="Leave",
        )
        with pytest.raises(BusinessRuleError) as excinfo:
            scheduling.confirm_assignment(
                booking=booking_factory(),
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=day_start,
                work_end=day_start + timedelta(hours=3),
            )
        assert _rule(excinfo.value) == "OPERATOR_ON_LEAVE"

    def test_machine_out_of_service_rule(
        self, day_start, booking_factory, tractor, rotavator, operator
    ):
        tractor.status = Machine.Status.OUT_OF_SERVICE
        tractor.save(update_fields=["status"])
        with pytest.raises(BusinessRuleError) as excinfo:
            scheduling.confirm_assignment(
                booking=booking_factory(),
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=day_start,
                work_end=day_start + timedelta(hours=3),
            )
        assert _rule(excinfo.value) == "MACHINE_OUT_OF_SERVICE"

    def test_machine_hard_stop_rule(self, day_start, booking_factory, tractor, rotavator, operator):
        tractor.engine_hours = Decimal("1300.00")  # 1300-900 = 400 >= 250 + 100
        tractor.save(update_fields=["engine_hours"])
        with pytest.raises(BusinessRuleError) as excinfo:
            scheduling.confirm_assignment(
                booking=booking_factory(),
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=day_start,
                work_end=day_start + timedelta(hours=3),
            )
        assert _rule(excinfo.value) == "MACHINE_HARD_STOP"

    def test_inactive_operator_rule(self, day_start, booking_factory, tractor, rotavator, operator):
        operator.is_active = False
        operator.save(update_fields=["is_active"])
        with pytest.raises(BusinessRuleError) as excinfo:
            scheduling.confirm_assignment(
                booking=booking_factory(),
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=day_start,
                work_end=day_start + timedelta(hours=3),
            )
        assert _rule(excinfo.value) == "OPERATOR_INACTIVE"

    def test_machine_type_mismatch_and_implement_rules(
        self, day_start, booking_factory, tractor, rotavator, operator, service_types
    ):
        with pytest.raises(BusinessRuleError) as excinfo:
            scheduling.confirm_assignment(
                booking=booking_factory(service_type=service_types["TRACTOR_ROTAVATOR"]),
                machine=tractor,
                implement=None,
                operator=operator,
                work_start=day_start,
                work_end=day_start + timedelta(hours=3),
            )
        assert _rule(excinfo.value) == "IMPLEMENT_REQUIRED"

        with pytest.raises(BusinessRuleError) as excinfo:
            scheduling.confirm_assignment(
                booking=booking_factory(service_type=service_types["COMBINE"]),
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=day_start,
                work_end=day_start + timedelta(hours=3),
            )
        assert _rule(excinfo.value) == "MACHINE_TYPE_MISMATCH"

    def test_workday_bounds(self, day_start, booking_factory, tractor, rotavator, operator):
        with pytest.raises(BusinessRuleError) as excinfo:
            scheduling.confirm_assignment(
                booking=booking_factory(),
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=day_start - timedelta(hours=1),
                work_end=day_start + timedelta(hours=2),
            )
        assert _rule(excinfo.value) == "OUTSIDE_WORKDAY"
        end_day = workday_bounds(future_day())[1]
        with pytest.raises(BusinessRuleError) as excinfo:
            scheduling.confirm_assignment(
                booking=booking_factory(),
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=end_day - timedelta(hours=1),
                work_end=end_day + timedelta(minutes=30),
            )
        assert _rule(excinfo.value) == "OUTSIDE_WORKDAY"

    def test_travel_time_between_villages(
        self,
        day_start,
        booking_factory,
        farmer,
        field,
        village,
        village_b,
        tractor,
        rotavator,
        operator,
    ):
        TravelTime.objects.create(from_village=village, to_village=village_b, minutes=90)
        TravelTime.objects.create(from_village=village_b, to_village=village, minutes=90)
        field_b = _second_compact_land(farmer, village_b, label="Mhow field")
        first_booking = booking_factory(
            window_start=day_start, window_end=day_start + timedelta(hours=5)
        )
        scheduling.confirm_assignment(
            booking=first_booking,
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=day_start,
            work_end=day_start + timedelta(hours=2),
        )
        second_booking = booking_factory(
            field=field_b,
            window_start=day_start + timedelta(hours=2),
            window_end=day_start + timedelta(hours=6),
        )
        # 08:00 end -> 09:00 start = 60 min gap, but Sanwer -> Mhow needs 90 min.
        with pytest.raises(BusinessRuleError) as excinfo:
            scheduling.confirm_assignment(
                booking=second_booking,
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=day_start + timedelta(hours=3),
                work_end=day_start + timedelta(hours=5),
            )
        assert _rule(excinfo.value) == "TRAVEL_INFEASIBLE"
        # 90-minute gap is enough.
        ok = scheduling.confirm_assignment(
            booking=second_booking,
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=day_start + timedelta(hours=3, minutes=30),
            work_end=day_start + timedelta(hours=5, minutes=30),
        )
        assert ok.pk

    def test_booking_already_assigned(
        self, day_start, booking_factory, tractor, rotavator, operator
    ):
        booking = booking_factory()
        scheduling.confirm_assignment(
            booking=booking,
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=day_start,
            work_end=day_start + timedelta(hours=2),
        )
        with pytest.raises(BusinessRuleError) as excinfo:
            scheduling.confirm_assignment(
                booking=booking,
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=day_start + timedelta(hours=4),
                work_end=day_start + timedelta(hours=6),
            )
        assert _rule(excinfo.value) == "BOOKING_ALREADY_ASSIGNED"


class TestManualAssignApi:
    def test_manual_assign_success_and_409_with_alternatives(
        self,
        staff_client,
        day_start,
        booking_factory,
        tractor,
        tractor_b,
        rotavator,
        operator,
    ):
        booking_a = booking_factory()
        payload = {
            "booking_id": booking_a.pk,
            "machine_id": tractor.pk,
            "implement_id": rotavator.pk,
            "operator_id": operator.pk,
            "work_start": day_start.isoformat(),
            "work_end": (day_start + timedelta(hours=3)).isoformat(),
        }
        first = staff_client.post("/api/v1/assignments", payload, format="json")
        assert first.status_code == 201, first.content
        assert first.json()["status"] == "CONFIRMED"

        booking_b = booking_factory()
        clash = staff_client.post(
            "/api/v1/assignments",
            {
                **payload,
                "booking_id": booking_b.pk,
                "work_start": (day_start + timedelta(hours=1)).isoformat(),
                "work_end": (day_start + timedelta(hours=4)).isoformat(),
            },
            format="json",
        )
        assert clash.status_code == 409
        error = clash.json()["error"]
        assert error["code"] == "SLOT_TAKEN"
        assert isinstance(error["alternatives"], list)

    def test_manual_assign_out_of_service_returns_422_rule(
        self, staff_client, day_start, booking_factory, tractor, rotavator, operator
    ):
        tractor.status = Machine.Status.OUT_OF_SERVICE
        tractor.save(update_fields=["status"])
        response = staff_client.post(
            "/api/v1/assignments",
            {
                "booking_id": booking_factory().pk,
                "machine_id": tractor.pk,
                "implement_id": rotavator.pk,
                "operator_id": operator.pk,
                "work_start": day_start.isoformat(),
                "work_end": (day_start + timedelta(hours=2)).isoformat(),
            },
            format="json",
        )
        assert response.status_code == 422
        assert response.json()["error"]["rule"] == "MACHINE_OUT_OF_SERVICE"

    def test_operator_cannot_manually_assign(self, operator_user, booking_factory):
        client = APIClient()
        client.force_authenticate(user=operator_user)
        response = client.post("/api/v1/assignments", {}, format="json")
        assert response.status_code == 403

    def test_cancel_assignment_frees_slot_and_reallocates(
        self, staff_client, day_start, booking_factory, tractor, rotavator, operator, operator_b
    ):
        booking = booking_factory()
        created = scheduling.confirm_assignment(
            booking=booking,
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=day_start,
            work_end=day_start + timedelta(hours=2),
        )
        booking.refresh_from_db()
        queue_ts = booking.queue_ts
        response = staff_client.post(
            f"/api/v1/assignments/{created.pk}/cancel",
            {"reason": "Farmer asked to reschedule"},
            format="json",
        )
        assert response.status_code == 200
        assert response.json()["status"] == "CANCELLED"
        booking.refresh_from_db()
        assert booking.queue_ts == queue_ts
        assert booking.status == Booking.Status.CONFIRMED  # allocator replanned it
        active = Assignment.objects.filter(booking=booking, status="CONFIRMED").get()
        assert active.pk != created.pk
        assert Operator.objects.filter(pk=operator_b.pk).exists()
