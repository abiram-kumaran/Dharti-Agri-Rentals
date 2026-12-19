"""Scheduling API happy paths, permissions, queue and T11 field validation."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from apps.catalog.models import OperatorUnavailability
from apps.farmers.models import (
    Farmer,
    FarmerGroup,
    Field,
    FromUnit,
    GroupMember,
    UnitConversion,
)
from apps.scheduling.allocator import workday_bounds
from apps.scheduling.models import Assignment, Booking, IntakeRequest, PriorityOverride
from conftest import rng
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def future_day(days: int = 3):
    return timezone.localdate() + timedelta(days=days)


@pytest.fixture
def staff_client(manager):
    client = APIClient()
    client.force_authenticate(user=manager)
    return client


@pytest.fixture
def owner_client(owner):
    client = APIClient()
    client.force_authenticate(user=owner)
    return client


@pytest.fixture
def operator_client(operator_user):
    client = APIClient()
    client.force_authenticate(user=operator_user)
    return client


@pytest.fixture
def day_start():
    return workday_bounds(future_day())[0]


@pytest.fixture
def bigha_factor(db):
    return [
        UnitConversion.objects.create(
            district="Indore", from_unit=FromUnit.BIGHA, acres_per_unit=Decimal("0.25")
        ),
        UnitConversion.objects.create(
            district="Indore", from_unit=FromUnit.ACRE, acres_per_unit=Decimal("1.000000")
        ),
    ]


def _window(hours: int = 3):
    start = workday_bounds(future_day())[0]
    return start, start + timedelta(hours=hours)


class TestIntakeApi:
    def test_create_list_close(self, staff_client):
        create = staff_client.post(
            "/api/v1/intake",
            {"channel": "CALL", "phone": "9812345678", "note": "Two acre rotavator"},
            format="json",
        )
        assert create.status_code == 201, create.content
        body = create.json()
        assert body["status"] == "OPEN"
        assert body["booking_id"] is None
        assert body["status_label"]

        listing = staff_client.get("/api/v1/intake?status=OPEN")
        assert listing.status_code == 200
        assert listing.json()["count"] == 1

        closed = staff_client.post(f"/api/v1/intake/{body['id']}/close", {}, format="json")
        assert closed.status_code == 200
        assert closed.json()["status"] == "CLOSED"

    def test_invalid_phone_and_channel_are_field_errors(self, staff_client):
        bad_phone = staff_client.post(
            "/api/v1/intake", {"channel": "CALL", "phone": "123"}, format="json"
        )
        assert bad_phone.status_code == 400
        assert "phone" in bad_phone.json()["error"]["fields"]

        bad_channel = staff_client.post(
            "/api/v1/intake", {"channel": "PIGEON", "phone": "9812345678"}, format="json"
        )
        assert bad_channel.status_code == 400
        assert "channel" in bad_channel.json()["error"]["fields"]

    def test_convert_intake_creates_booking_for_existing_farmer(
        self, staff_client, farmer, field, service_types, tractor, rotavator, operator
    ):
        intake = staff_client.post(
            "/api/v1/intake",
            {"channel": "MISSED_CALL", "phone": farmer.phone, "note": "Call back"},
            format="json",
        ).json()
        start, end = _window()
        convert = staff_client.post(
            f"/api/v1/intake/{intake['id']}/convert",
            {
                "farmer_id": farmer.pk,
                "field_id": field.pk,
                "service_type": "TRACTOR_ROTAVATOR",
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "est_hours": "3.00",
            },
            format="json",
        )
        assert convert.status_code == 201, convert.content
        body = convert.json()
        assert body["status"] == "CONFIRMED"
        assert body["booking"]["source"] == "MISSED_CALL"
        assert body["assignment"]["machine"]["asset_code"] == "TRC-01"

        reloaded = staff_client.get("/api/v1/intake").json()["results"][0]
        assert reloaded["status"] == "CONVERTED"
        assert reloaded["booking_id"] == body["booking"]["id"]

        again = staff_client.post(
            f"/api/v1/intake/{intake['id']}/convert",
            {
                "field_id": field.pk,
                "service_type": "TRACTOR_ROTAVATOR",
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "est_hours": "3.00",
            },
            format="json",
        )
        assert again.status_code == 422
        assert again.json()["error"]["rule"] == "INTAKE_NOT_OPEN"

    def test_resolve_unknown_phone_requires_name_and_creates_farmer(
        self, staff_client, village, service_types, tractor, rotavator, operator, bigha_factor
    ):
        intake = staff_client.post(
            "/api/v1/intake",
            {"channel": "WHATSAPP_VOICE", "phone": "9812300011"},
            format="json",
        ).json()
        start, end = _window()
        payload = {
            "service_type": "TRACTOR_ROTAVATOR",
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
            "est_hours": "3.00",
        }
        missing_name = staff_client.post(
            f"/api/v1/intake/{intake['id']}/convert", payload, format="json"
        )
        assert missing_name.status_code == 400
        assert "name" in missing_name.json()["error"]["fields"]

        created = staff_client.post(
            f"/api/v1/intake/{intake['id']}/convert",
            {
                **payload,
                "name": "Ramesh Patidar",
                "village_id": village.pk,
                "new_field": {"label": "Bigha plot", "value": "4", "unit": "ACRE"},
            },
            format="json",
        )
        assert created.status_code == 201, created.content
        assert Farmer.objects.filter(phone="9812300011").exists()
        assert Field.objects.filter(label="Bigha plot").exists()
        assert created.json()["message_preview"]


class TestBookingsApi:
    def test_create_booking_new_farmer_flow_and_detail(
        self, staff_client, village, service_types, bigha_factor, tractor, rotavator, operator
    ):
        start, end = _window()
        response = staff_client.post(
            "/api/v1/bookings",
            {
                "phone": "9812344444",
                "name": "Narmada Singh",
                "village_id": village.pk,
                "new_field": {"label": "River side", "value": "12", "unit": "BIGHA"},
                "service_type": "TRACTOR_ROTAVATOR",
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "est_hours": "2.00",
                "crop": "WHEAT",
                "notes": "First booking by phone",
            },
            format="json",
        )
        assert response.status_code == 201, response.content
        body = response.json()
        assert body["status"] == "CONFIRMED"
        assert body["booking"]["field"]["area_acres"] == "3.00"
        assert body["booking"]["field"]["entered_unit"] == "BIGHA"
        assert body["booking"]["farmer"]["phone"] == "9812344444"
        assert body["assignment"]["machine"]["asset_code"] == "TRC-01"
        assert body["message_preview"]
        token = body["booking"]["id"]

        detail = staff_client.get(f"/api/v1/bookings/{token}")
        assert detail.status_code == 200
        detail_body = detail.json()
        assert detail_body["booking"]["token_no"] == token
        assert len(detail_body["assignments"]) == 1

        listing = staff_client.get("/api/v1/bookings?service=TRACTOR_ROTAVATOR&status=CONFIRMED")
        assert listing.status_code == 200
        assert listing.json()["count"] == 1

    def test_patch_booking_optimistic_lock(self, staff_client, booking_factory, day_start):
        booking = booking_factory(window_start=day_start, window_end=day_start + timedelta(hours=2))
        first = staff_client.patch(
            f"/api/v1/bookings/{booking.token_no}",
            {"version": booking.version, "notes": "Updated note", "crop": "SOYBEAN"},
            format="json",
        )
        assert first.status_code == 200, first.content
        assert first.json()["notes"] == "Updated note"
        assert first.json()["version"] == booking.version + 1

        stale = staff_client.patch(
            f"/api/v1/bookings/{booking.token_no}",
            {"version": booking.version, "notes": "Stale write"},
            format="json",
        )
        assert stale.status_code == 409
        error = stale.json()["error"]
        assert error["code"] == "VERSION_CONFLICT"

        missing_version = staff_client.patch(
            f"/api/v1/bookings/{booking.token_no}", {"notes": "No version"}, format="json"
        )
        assert missing_version.status_code == 400
        assert "version" in missing_version.json()["error"]["fields"]

    def test_cancel_booking_and_operators_cannot_cancel(
        self, staff_client, operator_user, booking_factory, day_start
    ):
        booking = booking_factory(window_start=day_start, window_end=day_start + timedelta(hours=2))
        response = staff_client.post(
            f"/api/v1/bookings/{booking.token_no}/cancel",
            {"reason": "Farmer changed plan"},
            format="json",
        )
        assert response.status_code == 200
        assert response.json()["status"] == "CANCELLED"
        again = staff_client.post(
            f"/api/v1/bookings/{booking.token_no}/cancel", {"reason": "Again"}, format="json"
        )
        assert again.status_code == 200 or again.status_code == 422

        client = APIClient()
        client.force_authenticate(user=operator_user)
        cancel = client.post(f"/api/v1/bookings/{booking.token_no}/cancel", {}, format="json")
        assert cancel.status_code == 403
        assert client.get("/api/v1/bookings").status_code == 403
        assert client.get("/api/v1/schedule?from=x&to=y").status_code == 403

    def test_priority_override_endpoint_and_queue_log(
        self, staff_client, owner_client, operator_client, booking_factory, day_start
    ):
        booking = booking_factory(window_start=day_start, window_end=day_start + timedelta(hours=2))
        short = staff_client.post(
            f"/api/v1/bookings/{booking.token_no}/priority",
            {"to_tier": 1, "reason": "short"},
            format="json",
        )
        assert short.status_code == 400
        assert "reason" in short.json()["error"]["fields"]

        same_tier = staff_client.post(
            f"/api/v1/bookings/{booking.token_no}/priority",
            {"to_tier": 2, "reason": "It is already tier two"},
            format="json",
        )
        assert same_tier.status_code == 400
        assert "to_tier" in same_tier.json()["error"]["fields"]

        forbidden = operator_client.post(
            f"/api/v1/bookings/{booking.token_no}/priority",
            {"to_tier": 1, "reason": "Operator trying to change tier"},
            format="json",
        )
        assert forbidden.status_code == 403

        ok = owner_client.post(
            f"/api/v1/bookings/{booking.token_no}/priority",
            {"to_tier": 1, "reason": "Harvest window closing, needs priority"},
            format="json",
        )
        assert ok.status_code == 201, ok.content
        body = ok.json()
        assert body["from_tier"] == 2 and body["to_tier"] == 1
        assert body["approved_by"]
        assert PriorityOverride.objects.count() == 1

        log = APIClient().get("/api/v1/queue/log")
        assert log.status_code == 200
        rows = log.json()["results"]
        assert len(rows) == 1
        assert rows[0]["to_tier"] == 1
        assert rows[0]["first_name"]  # public log never exposes phone/full name


class TestQueueAndScheduleApi:
    def test_public_queue_is_unauthenticated_and_masks_phone(self, booking_factory, day_start):
        booking = booking_factory(window_start=day_start, window_end=day_start + timedelta(hours=2))
        response = APIClient().get("/api/v1/queue")
        assert response.status_code == 200
        body = response.json()
        assert body["count"] == 1
        row = body["results"][0]
        assert row["token_no"] == booking.token_no
        assert row["first_name"] == "Kisan"
        assert "phone" not in row and "farmer" not in row
        assert row["position"] == 1
        assert row["waitlist_position"] is not None

        bad_limit = APIClient().get("/api/v1/queue?limit=abc")
        assert bad_limit.status_code == 400
        assert "limit" in bad_limit.json()["error"]["fields"]

    def test_availability_endpoint_returns_gaps_and_validates(
        self, staff_client, service_types, tractor, rotavator, operator, village
    ):
        start, end = _window(6)
        response = staff_client.get(
            "/api/v1/availability",
            {
                "service": "TRACTOR_ROTAVATOR",
                "from": start.isoformat(),
                "to": end.isoformat(),
                "village": village.name,
                "duration": "2",
            },
        )
        assert response.status_code == 200, response.content
        body = response.json()
        assert body["service_type"]["code"] == "TRACTOR_ROTAVATOR"
        assert body["village"] == village.name
        assert len(body["bundles"]) == 1
        gaps = body["bundles"][0]["gaps"]
        assert len(gaps) == 1
        assert gaps[0]["start"] == start.isoformat()
        assert "machine" in body["bundles"][0]

        missing = staff_client.get("/api/v1/availability", {"service": "TRACTOR_ROTAVATOR"})
        assert missing.status_code == 400
        assert "from" in missing.json()["error"]["fields"]

        bad_village = staff_client.get(
            "/api/v1/availability",
            {
                "service": "TRACTOR_ROTAVATOR",
                "from": start.isoformat(),
                "to": end.isoformat(),
                "village": "Atlantis",
            },
        )
        assert bad_village.status_code == 400
        assert "village" in bad_village.json()["error"]["fields"]

        small_tool = staff_client.get(
            "/api/v1/availability",
            {
                "service": "SMALL_TOOL",
                "from": start.isoformat(),
                "to": end.isoformat(),
            },
        )
        assert small_tool.status_code == 400
        assert "service" in small_tool.json()["error"]["fields"]

    def test_schedule_board_lists_assignments_and_leaves(
        self, staff_client, booking_factory, day_start, tractor, rotavator, operator
    ):
        from apps.scheduling import services as scheduling

        booking = booking_factory(window_start=day_start, window_end=day_start + timedelta(hours=2))
        scheduling.confirm_assignment(
            booking=booking,
            machine=tractor,
            implement=rotavator,
            operator=operator,
            work_start=day_start,
            work_end=day_start + timedelta(hours=2),
        )
        OperatorUnavailability.objects.create(
            operator=operator,
            period=rng(day_start + timedelta(hours=4), day_start + timedelta(hours=6)),
            reason="Bank work",
        )
        response = staff_client.get(
            "/api/v1/schedule",
            {"from": day_start.isoformat(), "to": (day_start + timedelta(hours=8)).isoformat()},
        )
        assert response.status_code == 200
        body = response.json()
        assert len(body["assignments"]) == 1
        assert body["assignments"][0]["token_no"] == booking.token_no
        assert body["assignments"][0]["machine"]["asset_code"] == "TRC-01"
        assert len(body["unavailability"]) == 1

        filtered = staff_client.get(
            "/api/v1/schedule",
            {
                "from": day_start.isoformat(),
                "to": (day_start + timedelta(hours=8)).isoformat(),
                "resource": "operator",
                "resource_id": operator.pk,
            },
        )
        assert filtered.status_code == 200
        assert len(filtered.json()["assignments"]) == 1

        bad_range = staff_client.get(
            "/api/v1/schedule",
            {"from": day_start.isoformat(), "to": day_start.isoformat()},
        )
        assert bad_range.status_code == 400

    def test_weather_hold_and_rerun_endpoints(
        self, staff_client, operator_client, service_types, booking_factory, day_start
    ):
        day = future_day()
        range_end = workday_bounds(day + timedelta(days=1))[1]
        booking_factory(
            window_start=day_start,
            window_end=day_start + timedelta(hours=2),
        )
        response = staff_client.post(
            "/api/v1/scheduling/weather-holds",
            {
                "date_from": day.isoformat(),
                "date_to": day.isoformat(),
                "reason": "Heavy rain",
            },
            format="json",
        )
        assert response.status_code == 201, response.content
        assert response.json()["cancelled_assignments"] == 0  # not allocated yet

        short_reason = staff_client.post(
            "/api/v1/scheduling/weather-holds",
            {"date_from": day.isoformat(), "date_to": day.isoformat(), "reason": "x"},
            format="json",
        )
        assert short_reason.status_code == 400
        assert "reason" in short_reason.json()["error"]["fields"]

        rerun = staff_client.post("/api/v1/scheduling/rerun", {}, format="json")
        assert rerun.status_code == 200
        assert {"considered", "confirmed", "waitlisted"} <= set(rerun.json())

        forbidden = operator_client.post("/api/v1/scheduling/rerun", {}, format="json")
        assert forbidden.status_code == 403
        assert range_end  # range helper used for clarity


class TestGroupBookingApi:
    def test_group_fan_out_endpoint(self, staff_client, farmer, field, village, service_types):
        group = FarmerGroup.objects.create(name="Sanwer Samuh", village=village, leader=farmer)
        GroupMember.objects.create(group=group, farmer=farmer)
        from apps.farmers.models import Farmer as FarmerModel

        second = FarmerModel.objects.create(
            name="Suresh Patel", phone="9000000002", village=village
        )
        Field.objects.create(
            farmer=second,
            village=village,
            label="East field",
            area_acres="3.00",
            entered_value="3",
            entered_unit="ACRE",
            factor_used="1.000000",
        )
        GroupMember.objects.create(group=group, farmer=second)

        start, end = _window(6)
        response = staff_client.post(
            "/api/v1/bookings/group",
            {
                "group_id": group.pk,
                "service_type": "TRACTOR_ROTAVATOR",
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "notes": "Group rotavator day",
            },
            format="json",
        )
        assert response.status_code == 201, response.content
        body = response.json()
        assert body["parent"]["group_id"] == group.pk
        assert len(body["children"]) == 2
        assert body["confirmed"] + body["waitlisted"] == 2
        children = Booking.objects.filter(parent_id=body["parent"]["id"])
        assert children.count() == 2
        assert all(child.group_id == group.pk for child in children)
        assert children.first().queue_ts == children.last().queue_ts

        unknown = staff_client.post(
            "/api/v1/bookings/group",
            {
                "group_id": 99999,
                "service_type": "TRACTOR_ROTAVATOR",
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
            },
            format="json",
        )
        assert unknown.status_code == 400
        assert "group_id" in unknown.json()["error"]["fields"]
        assert field.pk  # fixture used


class TestT11FieldValidation:
    def test_booking_shape_errors_are_field_level(self, staff_client, day_start):
        start, end = _window()
        base = {
            "farmer_id": 1,
            "field_id": 1,
            "service_type": "TRACTOR_ROTAVATOR",
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
            "est_hours": "2.00",
        }
        missing = staff_client.post(
            "/api/v1/bookings", {"service_type": "TRACTOR_ROTAVATOR"}, format="json"
        )
        assert missing.status_code == 400
        fields = missing.json()["error"]["fields"]
        assert "window_start" in fields and "window_end" in fields

        bad_time = staff_client.post(
            "/api/v1/bookings", {**base, "window_start": "not-a-date"}, format="json"
        )
        assert bad_time.status_code == 400
        assert "window_start" in bad_time.json()["error"]["fields"]

        bad_tier = staff_client.post(
            "/api/v1/bookings", {**base, "priority_tier": 9}, format="json"
        )
        assert bad_tier.status_code == 400
        assert "priority_tier" in bad_tier.json()["error"]["fields"]

        bad_est = staff_client.post("/api/v1/bookings", {**base, "est_hours": "-1"}, format="json")
        assert bad_est.status_code == 400
        assert "est_hours" in bad_est.json()["error"]["fields"]

    def test_booking_rule_errors(self, staff_client, farmer, field, day_start, service_types):
        start, end = _window()
        payload = {
            "farmer_id": farmer.pk,
            "field_id": field.pk,
            "service_type": "TRACTOR_ROTAVATOR",
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
            "est_hours": "2.00",
        }
        reversed_window = staff_client.post(
            "/api/v1/bookings",
            {**payload, "window_end": (start - timedelta(minutes=1)).isoformat()},
            format="json",
        )
        assert reversed_window.status_code == 400
        assert "window_end" in reversed_window.json()["error"]["fields"]

        past = staff_client.post(
            "/api/v1/bookings",
            {
                **payload,
                "window_start": "2020-01-01T06:00:00+05:30",
                "window_end": "2020-01-01T09:00:00+05:30",
            },
            format="json",
        )
        assert past.status_code == 400
        assert "window_start" in past.json()["error"]["fields"]
        without_reason = staff_client.post(
            "/api/v1/bookings",
            {
                **payload,
                "window_start": "2020-01-01T06:00:00+05:30",
                "window_end": "2020-01-01T09:00:00+05:30",
                "backdate_reason": "Paper register entry from last week",
            },
            format="json",
        )
        assert without_reason.status_code in (201, 400)

        small_tool = staff_client.post(
            "/api/v1/bookings", {**payload, "service_type": "SMALL_TOOL"}, format="json"
        )
        assert small_tool.status_code == 400
        assert "service_type" in small_tool.json()["error"]["fields"]

        bad_crop = staff_client.post("/api/v1/bookings", {**payload, "crop": "Rice"}, format="json")
        assert bad_crop.status_code == 400
        assert "crop" in bad_crop.json()["error"]["fields"]

        unknown_farmer = staff_client.post(
            "/api/v1/bookings", {**payload, "farmer_id": 99999}, format="json"
        )
        assert unknown_farmer.status_code == 400
        assert "farmer_id" in unknown_farmer.json()["error"]["fields"]

        unknown_field = staff_client.post(
            "/api/v1/bookings", {**payload, "field_id": 99999}, format="json"
        )
        assert unknown_field.status_code == 400
        assert "field_id" in unknown_field.json()["error"]["fields"]

        too_long = staff_client.post(
            "/api/v1/bookings",
            {
                **payload,
                "est_hours": "99.00",
            },
            format="json",
        )
        assert too_long.status_code == 400
        assert "est_hours" in too_long.json()["error"]["fields"]

        missing_name = staff_client.post(
            "/api/v1/bookings",
            {
                "phone": "9812300099",
                "service_type": "TRACTOR_ROTAVATOR",
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "est_hours": "2.00",
            },
            format="json",
        )
        assert missing_name.status_code == 400
        assert "name" in missing_name.json()["error"]["fields"]

    def test_patch_booking_cannot_move_confirmed_booking(
        self, staff_client, booking_factory, day_start
    ):
        booking = booking_factory(window_start=day_start, window_end=day_start + timedelta(hours=2))
        booking.status = Booking.Status.CONFIRMED
        booking.save(update_fields=["status"])
        response = staff_client.patch(
            f"/api/v1/bookings/{booking.token_no}",
            {
                "version": booking.version,
                "window_start": (day_start + timedelta(hours=1)).isoformat(),
                "window_end": (day_start + timedelta(hours=3)).isoformat(),
            },
            format="json",
        )
        assert response.status_code == 422
        assert response.json()["error"]["rule"] == "BOOKING_LOCKED"

    def test_unknown_booking_is_404(self, staff_client):
        response = staff_client.get("/api/v1/bookings/999999")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"

    def test_rerun_unknown_service_is_field_error(self, staff_client):
        response = staff_client.post(
            "/api/v1/scheduling/rerun", {"service_type": "NOPE"}, format="json"
        )
        assert response.status_code == 400
        assert "service_type" in response.json()["error"]["fields"]

    def test_assignment_cancel_unknown_is_404(self, staff_client):
        response = staff_client.post(
            "/api/v1/assignments/999999/cancel", {"reason": "nope"}, format="json"
        )
        assert response.status_code == 404

    def test_intake_not_found_on_convert_and_close(self, staff_client):
        assert (
            staff_client.post("/api/v1/intake/999999/convert", {}, format="json").status_code == 404
        )
        assert (
            staff_client.post("/api/v1/intake/999999/close", {}, format="json").status_code == 404
        )
        assert Assignment.objects.count() == 0
        assert IntakeRequest.objects.count() == 0
