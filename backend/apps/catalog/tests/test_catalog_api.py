"""Catalog endpoints: service types, machines, operators, operator leave rerun."""

from __future__ import annotations

from datetime import timedelta

import pytest
from apps.catalog.models import OperatorUnavailability
from apps.scheduling import services as scheduling_services
from apps.scheduling.allocator import workday_bounds
from apps.scheduling.models import Assignment, Booking
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def future_day():
    return timezone.localdate() + timedelta(days=3)


@pytest.fixture
def staff_client(manager):
    client = APIClient()
    client.force_authenticate(user=manager)
    return client


class TestServiceTypes:
    def test_list_service_types_is_authenticated_read(self, staff_client, service_types):
        response = staff_client.get("/api/v1/service-types")
        assert response.status_code == 200
        codes = {row["code"] for row in response.json()}
        assert {"TRACTOR_ROTAVATOR", "SEED_DRILL", "COMBINE", "STRAW_REAPER", "SMALL_TOOL"} <= codes

    def test_unauthenticated_rejected(self, service_types):
        assert APIClient().get("/api/v1/service-types").status_code == 401

    def test_operator_can_read_service_types(self, operator_user, service_types):
        client = APIClient()
        client.force_authenticate(user=operator_user)
        assert client.get("/api/v1/service-types").status_code == 200


class TestMachineEndpoints:
    def test_create_tractor_requires_service_interval(self, staff_client, village):
        response = staff_client.post(
            "/api/v1/machines",
            {
                "asset_code": "TRC-99",
                "kind": "POWER_UNIT",
                "machine_type": "TRACTOR",
                "home_village_id": village.pk,
            },
            format="json",
        )
        assert response.status_code == 400
        assert "service_interval_hours" in response.json()["error"]["fields"]

    def test_create_implement_rejects_service_interval(self, staff_client, village):
        response = staff_client.post(
            "/api/v1/machines",
            {
                "asset_code": "ROT-99",
                "kind": "IMPLEMENT",
                "machine_type": "ROTAVATOR",
                "service_interval_hours": "250",
                "home_village_id": village.pk,
            },
            format="json",
        )
        assert response.status_code == 400
        assert "service_interval_hours" in response.json()["error"]["fields"]

    def test_create_and_patch_machine(self, staff_client, village):
        create = staff_client.post(
            "/api/v1/machines",
            {
                "asset_code": "TRC-99",
                "kind": "POWER_UNIT",
                "machine_type": "TRACTOR",
                "engine_hours": "120.50",
                "service_interval_hours": "250.00",
                "last_service_hours": "0",
                "home_village_id": village.pk,
            },
            format="json",
        )
        assert create.status_code == 201, create.content
        machine_id = create.json()["id"]
        assert create.json()["home_village_name"] == village.name

        patch = staff_client.patch(
            f"/api/v1/machines/{machine_id}",
            {"status": "OUT_OF_SERVICE", "service_interval_hours": "300.00"},
            format="json",
        )
        assert patch.status_code == 200
        assert patch.json()["status"] == "OUT_OF_SERVICE"
        assert patch.json()["service_interval_hours"] == "300.00"

    def test_duplicate_asset_code_is_field_error(self, staff_client, tractor, village):
        response = staff_client.post(
            "/api/v1/machines",
            {
                "asset_code": tractor.asset_code,
                "kind": "POWER_UNIT",
                "machine_type": "TRACTOR",
                "service_interval_hours": "250",
                "home_village_id": village.pk,
            },
            format="json",
        )
        assert response.status_code == 400
        assert "asset_code" in response.json()["error"]["fields"]

    def test_list_and_filter_machines(self, staff_client, tractor, rotavator):
        response = staff_client.get("/api/v1/machines?machine_type=ROTAVATOR")
        assert response.status_code == 200
        codes = [row["asset_code"] for row in response.json()]
        assert codes == [rotavator.asset_code]

    def test_operator_cannot_create_machine(self, operator_user):
        client = APIClient()
        client.force_authenticate(user=operator_user)
        response = client.post(
            "/api/v1/machines",
            {"asset_code": "X", "kind": "IMPLEMENT", "machine_type": "ROTAVATOR"},
            format="json",
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"


class TestOperatorEndpoints:
    def test_create_and_patch_operator(self, staff_client, village):
        create = staff_client.post(
            "/api/v1/operators",
            {"name": "Sunil Patidar", "hourly_wage": "160.00", "home_village_id": village.pk},
            format="json",
        )
        assert create.status_code == 201, create.content
        operator_id = create.json()["id"]
        patch = staff_client.patch(
            f"/api/v1/operators/{operator_id}",
            {"is_active": False, "hourly_wage": "170.00"},
            format="json",
        )
        assert patch.status_code == 200
        assert patch.json()["is_active"] is False
        assert patch.json()["hourly_wage"] == "170.00"

    def test_short_operator_name_is_field_error(self, staff_client):
        response = staff_client.post("/api/v1/operators", {"name": "S"}, format="json")
        assert response.status_code == 400
        assert "name" in response.json()["error"]["fields"]

    def test_list_operators(self, staff_client, operator, operator_b):
        response = staff_client.get("/api/v1/operators")
        assert response.status_code == 200
        names = {row["name"] for row in response.json()}
        assert {operator.name, operator_b.name} <= names


class TestOperatorLeave:
    def test_leave_endpoint_rejects_overlapping_leave_with_field_error(
        self, staff_client, operator
    ):
        start = timezone.now() + timedelta(days=2)
        end = start + timedelta(hours=8)
        first = staff_client.post(
            f"/api/v1/operators/{operator.pk}/unavailability",
            {"start": start.isoformat(), "end": end.isoformat(), "reason": "Family function"},
            format="json",
        )
        assert first.status_code == 201, first.content
        overlap = staff_client.post(
            f"/api/v1/operators/{operator.pk}/unavailability",
            {
                "start": (start + timedelta(hours=4)).isoformat(),
                "end": (end + timedelta(hours=2)).isoformat(),
                "reason": "Overlap attempt",
            },
            format="json",
        )
        assert overlap.status_code == 400
        assert "period" in overlap.json()["error"]["fields"]

    def test_leave_triggers_allocator_rerun_to_other_operator(
        self,
        staff_client,
        service_types,
        tractor,
        rotavator,
        operator,
        operator_b,
        farmer,
        field,
        village,
    ):
        day = future_day()
        start, _ = workday_bounds(day)
        # Restrict the first pick to `operator` by deactivating `operator_b` during booking.
        operator_b.is_active = False
        operator_b.save(update_fields=["is_active"])
        result = scheduling_services.create_booking(
            service_type="TRACTOR_ROTAVATOR",
            window_start=start,
            window_end=start + timedelta(hours=3),
            farmer=farmer,
            field=field,
        )
        assert result["status"] == Booking.Status.CONFIRMED
        booking = result["booking"]
        assert result["assignment"].operator_id == operator.pk
        original_queue_ts = booking.queue_ts

        operator_b.is_active = True
        operator_b.save(update_fields=["is_active"])
        response = staff_client.post(
            f"/api/v1/operators/{operator.pk}/unavailability",
            {
                "start": start.isoformat(),
                "end": (start + timedelta(hours=6)).isoformat(),
                "reason": "Went to village wedding",
            },
            format="json",
        )
        assert response.status_code == 201, response.content

        old_assignment = Assignment.objects.get(pk=result["assignment"].pk)
        assert old_assignment.status == Assignment.Status.CANCELLED
        assert old_assignment.cancel_reason == "OPERATOR_LEAVE"
        booking.refresh_from_db()
        assert booking.status == Booking.Status.CONFIRMED
        assert booking.queue_ts == original_queue_ts  # never loses its place
        new_assignment = (
            Assignment.objects.filter(booking=booking)
            .exclude(status=Assignment.Status.CANCELLED)
            .get()
        )
        assert new_assignment.operator_id == operator_b.pk
        assert new_assignment.work_period.lower == start

    def test_operator_can_add_own_leave_only(self, operator_user, operator, operator_b):
        client = APIClient()
        client.force_authenticate(user=operator_user)
        start = timezone.now() + timedelta(days=4)
        end = start + timedelta(hours=6)
        own = client.post(
            f"/api/v1/operators/{operator.pk}/unavailability",
            {"start": start.isoformat(), "end": end.isoformat(), "reason": "Sick leave"},
            format="json",
        )
        assert own.status_code == 201
        other = client.post(
            f"/api/v1/operators/{operator_b.pk}/unavailability",
            {"start": start.isoformat(), "end": end.isoformat(), "reason": "Not mine"},
            format="json",
        )
        assert other.status_code == 404
        assert OperatorUnavailability.objects.filter(operator=operator).count() == 1

    def test_staff_leave_list(self, staff_client, operator):
        start = timezone.now() + timedelta(days=2)
        staff_client.post(
            f"/api/v1/operators/{operator.pk}/unavailability",
            {
                "start": start.isoformat(),
                "end": (start + timedelta(hours=4)).isoformat(),
                "reason": "Training",
            },
            format="json",
        )
        response = staff_client.get(f"/api/v1/operators/{operator.pk}/unavailability")
        assert response.status_code == 200
        rows = response.json()
        assert len(rows) == 1
        assert rows[0]["reason"] == "Training"
        assert rows[0]["operator"] == operator.pk
        assert isinstance(rows[0]["start"], str)
