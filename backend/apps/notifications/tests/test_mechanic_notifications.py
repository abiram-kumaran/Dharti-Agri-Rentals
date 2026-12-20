"""Tests for role-based notifications inbox across all 4 roles and strict isolation."""

from __future__ import annotations

import pytest
from apps.accounts.models import Role, User
from apps.catalog.models import Machine
from apps.farmers.models import Village
from apps.notifications.models import Outbox
from apps.notifications.services import enqueue


@pytest.mark.django_db
def test_role_based_notifications_strict_isolation(api_client):
    mech1 = User.objects.create_user(phone="9876577001", name="Mech One", role=Role.MECHANIC)
    mech2 = User.objects.create_user(phone="9876577002", name="Mech Two", role=Role.MECHANIC)
    owner = User.objects.create_user(phone="9876577003", name="Owner User", role=Role.OWNER)
    manager = User.objects.create_user(phone="9876577004", name="Manager User", role=Role.MANAGER)
    operator = User.objects.create_user(phone="9876577005", name="Op User", role=Role.OPERATOR)

    v = Village.objects.create(name="AlertVille", district="Indore")
    m = Machine.objects.create(
        asset_code="TRC-77",
        kind=Machine.Kind.POWER_UNIT,
        machine_type=Machine.MachineType.TRACTOR,
        home_village=v,
    )

    # Operator submits breakdown -> routes MECHANIC_ALERT to mech1.
    api_client.force_authenticate(user=operator)
    bd_resp = api_client.post(
        "/api/v1/breakdowns",
        {"machine_id": m.pk, "description": "Clutch plate slipped"},
        format="json",
    )
    assert bd_resp.status_code == 201

    other_alert = enqueue(
        "MECHANIC_ALERT",
        payload={"machine": "CMB-99", "description": "Belt noise", "village": "Sanwer"},
        phone=mech2.phone,
    )
    farmer_msg = enqueue(
        "BOOKING_CONFIRMED",
        payload={
            "farmer_name": "Test Farmer",
            "token_no": 12,
            "service_name": "Seed Drill",
            "date": "22-12-2026",
            "time": "8:00 AM",
            "operator_name": "Op",
            "operator_phone": "9876577005",
        },
        phone=mech1.phone,
    )

    # Owner suspends operator with a message -> goes ONLY to operator's inbox.
    api_client.force_authenticate(user=owner)
    susp = api_client.post(
        f"/api/v1/employees/{operator.pk}/status",
        {"status": "SUSPENDED", "message": "Report to office before next shift"},
        format="json",
    )
    assert susp.status_code == 200
    assert susp.json()["employment_status"] == "SUSPENDED"

    # Mechanic 1 sees ONLY TRC-77 alert (not mech2's alert, not farmer msg, not operator notice).
    api_client.force_authenticate(user=mech1)
    m_body = api_client.get("/api/v1/notifications/me").json()
    assert m_body["count"] == 1
    assert m_body["results"][0]["payload"]["machine"] == "TRC-77"
    assert api_client.get("/api/v1/outbox").status_code == 403
    assert api_client.post(f"/api/v1/notifications/me/{other_alert.pk}/ack").status_code == 404
    assert api_client.post(f"/api/v1/notifications/me/{farmer_msg.pk}/ack").status_code == 404

    own_id = m_body["results"][0]["message_id"]
    ack = api_client.post(f"/api/v1/notifications/me/{own_id}/ack")
    assert ack.status_code == 200
    assert ack.json()["status"] == Outbox.Status.SENT
    assert ack.json()["acknowledged"] is True
    assert api_client.get("/api/v1/notifications/me").json()["unread_count"] == 0
    # Underlying shared Outbox row delivery status MUST NOT be flipped by a single user's ack.
    assert Outbox.objects.get(pk=own_id).status == Outbox.Status.PENDING

    # Suspended operator CAN still view their own EMPLOYEE_STATUS notification (and ONLY that).
    api_client.force_authenticate(user=operator)
    op_body = api_client.get("/api/v1/notifications/me").json()
    assert op_body["count"] == 1
    assert op_body["results"][0]["template_code"] == "EMPLOYEE_STATUS"
    assert "Report to office" in op_body["results"][0]["rendered_text"]

    # Manager STILL sees both MECHANIC_ALERTs as UNREAD even though mech1 acked one!
    api_client.force_authenticate(user=manager)
    mgr_body = api_client.get("/api/v1/notifications/me").json()
    codes = {r["template_code"] for r in mgr_body["results"]}
    assert "MECHANIC_ALERT" in codes
    assert "EMPLOYEE_STATUS" not in codes
    assert mgr_body["count"] == 2
    assert mgr_body["unread_count"] == 2

    # Manager acks own_id -> manager unread drops to 1, while owner STILL has 2 unread!
    assert api_client.post(f"/api/v1/notifications/me/{own_id}/ack").status_code == 200
    assert api_client.get("/api/v1/notifications/me").json()["unread_count"] == 1

    # Owner also sees operational alerts independently (still 2 unread), NOT private status notice.
    api_client.force_authenticate(user=owner)
    own_body = api_client.get("/api/v1/notifications/me").json()
    own_codes = {r["template_code"] for r in own_body["results"]}
    assert "EMPLOYEE_STATUS" not in own_codes
    assert own_body["unread_count"] == 2
