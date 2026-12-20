"""Tests for Employee management RBAC and Maintenance Add Machine permissions."""

from __future__ import annotations

import pytest
from apps.accounts.models import Role, User
from apps.catalog.models import Operator
from apps.farmers.models import Village


@pytest.fixture
def roles_data(db):
    village = Village.objects.create(name="EmpVillage", district="Indore")
    owner = User.objects.create_user(phone="9876588001", name="Emp Owner", role=Role.OWNER)
    manager = User.objects.create_user(phone="9876588002", name="Emp Manager", role=Role.MANAGER)
    mechanic = User.objects.create_user(phone="9876588003", name="Emp Mechanic", role=Role.MECHANIC)
    operator = User.objects.create_user(phone="9876588004", name="Emp Operator", role=Role.OPERATOR)
    return {
        "village": village,
        "owner": owner,
        "manager": manager,
        "mechanic": mechanic,
        "operator": operator,
    }


@pytest.mark.django_db
def test_owner_can_manage_managers_and_operators_and_machines(api_client, roles_data):
    api_client.force_authenticate(user=roles_data["owner"])

    # Create Manager
    m_resp = api_client.post(
        "/api/v1/employees/managers",
        {"name": "New Manager", "phone": "9876588010", "password": "strongpassword1"},
        format="json",
    )
    assert m_resp.status_code == 201
    mgr_id = m_resp.json()["id"]
    assert m_resp.json()["role"] == Role.MANAGER

    # Edit/deactivate Manager
    patch_m = api_client.patch(
        f"/api/v1/employees/managers/{mgr_id}",
        {"name": "Updated Manager", "is_active": False},
        format="json",
    )
    assert patch_m.status_code == 200
    assert patch_m.json()["is_active"] is False

    # Create Operator with login account
    op_resp = api_client.post(
        "/api/v1/employees/operators",
        {
            "name": "New Op",
            "hourly_wage": "150.00",
            "home_village_id": roles_data["village"].pk,
            "phone": "9876588011",
            "password": "strongpassword2",
        },
        format="json",
    )
    assert op_resp.status_code == 201
    assert op_resp.json()["phone"] == "9876588011"
    op_id = op_resp.json()["id"]

    # Deactivate operator syncs linked user
    patch_op = api_client.patch(
        f"/api/v1/employees/operators/{op_id}", {"is_active": False}, format="json"
    )
    assert patch_op.status_code == 200
    assert Operator.objects.get(pk=op_id).user.is_active is False

    # List employees returns both sections
    lst = api_client.get("/api/v1/employees")
    assert lst.status_code == 200
    assert "managers" in lst.json() and "operators" in lst.json()

    # Create Machine
    mach = api_client.post(
        "/api/v1/machines",
        {
            "asset_code": "T-99",
            "kind": "POWER_UNIT",
            "machine_type": "TRACTOR",
            "engine_hours": "10.00",
            "service_interval_hours": "250.00",
        },
        format="json",
    )
    assert mach.status_code == 201


@pytest.mark.django_db
def test_manager_can_add_operators_and_machines_but_not_managers(api_client, roles_data):
    api_client.force_authenticate(user=roles_data["manager"])

    # Cannot create or edit managers
    assert (
        api_client.post(
            "/api/v1/employees/managers",
            {"name": "Sneaky Mgr", "phone": "9876588020", "password": "strongpassword"},
            format="json",
        ).status_code
        == 403
    )
    assert (
        api_client.patch(
            f"/api/v1/employees/managers/{roles_data['manager'].pk}",
            {"name": "Renamed"},
            format="json",
        ).status_code
        == 403
    )

    # Can view employees & add operator (without login phone)
    assert api_client.get("/api/v1/employees").status_code == 200
    op_resp = api_client.post(
        "/api/v1/employees/operators",
        {"name": "Field Op", "hourly_wage": "125.00"},
        format="json",
    )
    assert op_resp.status_code == 201

    # Can add machine
    mach = api_client.post(
        "/api/v1/machines",
        {
            "asset_code": "T-98",
            "kind": "POWER_UNIT",
            "machine_type": "TRACTOR",
            "service_interval_hours": "250.00",
        },
        format="json",
    )
    assert mach.status_code == 201


@pytest.mark.django_db
def test_mechanic_can_view_machines_only_not_add_or_manage_employees(api_client, roles_data):
    api_client.force_authenticate(user=roles_data["mechanic"])
    assert api_client.get("/api/v1/machines").status_code == 200
    assert (
        api_client.post(
            "/api/v1/machines",
            {"asset_code": "T-97", "kind": "POWER_UNIT", "machine_type": "TRACTOR"},
            format="json",
        ).status_code
        == 403
    )
    assert api_client.get("/api/v1/employees").status_code == 403
    assert (
        api_client.post("/api/v1/employees/operators", {"name": "Nope"}, format="json").status_code
        == 403
    )


@pytest.mark.django_db
def test_operator_cannot_add_any_user_or_machine(api_client, roles_data):
    api_client.force_authenticate(user=roles_data["operator"])
    assert api_client.get("/api/v1/employees").status_code == 403
    assert (
        api_client.post(
            "/api/v1/employees/managers",
            {"name": "Nope", "phone": "9876588030", "password": "strongpassword"},
            format="json",
        ).status_code
        == 403
    )
    assert (
        api_client.post("/api/v1/employees/operators", {"name": "Nope"}, format="json").status_code
        == 403
    )
    assert (
        api_client.post(
            "/api/v1/farmers",
            {"name": "Nope", "phone": "9876588031", "village_id": roles_data["village"].pk},
            format="json",
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            "/api/v1/machines",
            {"asset_code": "T-96", "kind": "POWER_UNIT", "machine_type": "TRACTOR"},
            format="json",
        ).status_code
        == 403
    )


@pytest.mark.django_db
def test_mechanic_crud_and_suspend_terminate_rbac(api_client, roles_data):
    from apps.notifications.models import Outbox

    owner = roles_data["owner"]
    manager = roles_data["manager"]
    operator = roles_data["operator"]

    # Manager CAN add mechanic and suspend/terminate mechanic or operator
    api_client.force_authenticate(user=manager)
    mech_resp = api_client.post(
        "/api/v1/employees/mechanics",
        {"name": "Field Mechanic", "phone": "9876588040", "password": "strongpassword3"},
        format="json",
    )
    assert mech_resp.status_code == 201
    mech_id = mech_resp.json()["id"]

    # Manager CANNOT suspend/terminate another manager
    other_mgr = User.objects.create_user(
        phone="9876588041", name="Other Manager", role=Role.MANAGER
    )
    assert (
        api_client.post(
            f"/api/v1/employees/{other_mgr.pk}/status",
            {"status": "SUSPENDED", "message": "Trying unauthorized action"},
            format="json",
        ).status_code
        == 403
    )

    # Manager suspends mechanic with required message
    bad_msg = api_client.post(
        f"/api/v1/employees/{mech_id}/status",
        {"status": "SUSPENDED", "message": "hi"},
        format="json",
    )
    assert bad_msg.status_code == 400

    susp = api_client.post(
        f"/api/v1/employees/{mech_id}/status",
        {"status": "SUSPENDED", "message": "Audit pending for spare parts"},
        format="json",
    )
    assert susp.status_code == 200
    assert susp.json()["employment_status"] == "SUSPENDED"
    assert susp.json()["is_active"] is True  # keeps login so they can see notice
    assert Outbox.objects.filter(phone="9876588040", template_code="EMPLOYEE_STATUS").count() == 1

    # Owner terminates operator & manager: login stays enabled ONLY for Notifications tab
    api_client.force_authenticate(user=owner)
    term_op = api_client.post(
        f"/api/v1/employees/{operator.pk}/status",
        {"status": "TERMINATED", "message": "Contract ended effective today"},
        format="json",
    )
    assert term_op.status_code == 200
    assert term_op.json()["employment_status"] == "TERMINATED"
    assert term_op.json()["is_active"] is True

    term_mgr = api_client.post(
        f"/api/v1/employees/{other_mgr.pk}/status",
        {"status": "TERMINATED", "message": "Role closed by owner decision"},
        format="json",
    )
    assert term_mgr.status_code == 200
    assert term_mgr.json()["employment_status"] == "TERMINATED"
    assert term_mgr.json()["is_active"] is True

    # Restricted manager cannot access employees/farmers/etc. (only /auth/me & /notifications/me)
    api_client.force_authenticate(user=User.objects.get(pk=other_mgr.pk))
    assert api_client.get("/api/v1/auth/me").status_code == 200
    assert api_client.get("/api/v1/notifications/me").status_code == 200
    blocked = api_client.get("/api/v1/employees")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "ACCOUNT_RESTRICTED"
    assert api_client.get("/api/v1/farmers").status_code == 403

    # Owner reactivates mechanic -> immediately regains access
    api_client.force_authenticate(user=owner)
    react = api_client.post(
        f"/api/v1/employees/{mech_id}/status",
        {"status": "ACTIVE", "message": "Cleared to resume workshop duty"},
        format="json",
    )
    assert react.status_code == 200
    assert react.json()["employment_status"] == "ACTIVE"
    api_client.force_authenticate(user=User.objects.get(pk=mech_id))
    assert api_client.get("/api/v1/machines").status_code == 200


@pytest.mark.django_db
def test_restricted_users_jwt_lockdown_and_reinstatement(api_client, roles_data):
    from apps.notifications.services import enqueue

    owner = roles_data["owner"]
    operator = roles_data["operator"]
    mechanic = roles_data["mechanic"]
    operator.set_password("oppass1234")
    operator.save(update_fields=["password"])
    mechanic.set_password("mechpass1234")
    mechanic.save(update_fields=["password"])

    # Create a MECHANIC_ALERT addressed to mechanic before suspension
    enqueue(
        "MECHANIC_ALERT",
        payload={"machine": "TRC-01", "description": "Engine noise", "village": "Sanwer"},
        phone=mechanic.phone,
    )

    # Suspend mechanic via owner
    api_client.force_authenticate(user=owner)
    assert (
        api_client.post(
            f"/api/v1/employees/{mechanic.pk}/status",
            {"status": "SUSPENDED", "message": "Workshop review pending"},
            format="json",
        ).status_code
        == 200
    )

    # Mechanic logs in with REAL JWT token
    api_client.force_authenticate(user=None)
    login = api_client.post(
        "/api/v1/auth/login", {"phone": mechanic.phone, "password": "mechpass1234"}, format="json"
    )
    assert login.status_code == 200
    assert login.json()["user"]["employment_status"] == "SUSPENDED"
    mech_tok = login.json()["access"]
    hdr = {"HTTP_AUTHORIZATION": f"Bearer {mech_tok}"}

    # Allowed: /auth/me and /notifications/me (only personal status notice, NOT MECHANIC_ALERT)
    assert api_client.get("/api/v1/auth/me", **hdr).status_code == 200
    notifs = api_client.get("/api/v1/notifications/me", **hdr)
    assert notifs.status_code == 200
    assert {r["template_code"] for r in notifs.json()["results"]} == {"EMPLOYEE_STATUS"}

    # Blocked: ALL other endpoints (even IsAuthenticated-only ones like /service-types!)
    for path in (
        "/api/v1/service-types",
        "/api/v1/machines",
        "/api/v1/maintenance/due",
        "/api/v1/breakdowns",
        "/api/v1/parts",
        "/api/v1/outbox",
    ):
        resp = api_client.get(path, **hdr)
        assert resp.status_code == 403, f"Expected 403 on {path}, got {resp.status_code}"
        assert resp.json()["error"]["code"] == "ACCOUNT_RESTRICTED"

    # Acknowledge their own suspension notice works
    notice_id = notifs.json()["results"][0]["message_id"]
    assert api_client.post(f"/api/v1/notifications/me/{notice_id}/ack", **hdr).status_code == 200

    # Terminate operator -> can log in and read ONLY own termination notice
    api_client.force_authenticate(user=owner)
    assert (
        api_client.post(
            f"/api/v1/employees/{operator.pk}/status",
            {"status": "TERMINATED", "message": "Seasonal contract concluded"},
            format="json",
        ).status_code
        == 200
    )
    api_client.force_authenticate(user=None)
    op_login = api_client.post(
        "/api/v1/auth/login", {"phone": operator.phone, "password": "oppass1234"}, format="json"
    )
    assert op_login.status_code == 200
    assert op_login.json()["user"]["employment_status"] == "TERMINATED"
    op_hdr = {"HTTP_AUTHORIZATION": f"Bearer {op_login.json()['access']}"}
    assert api_client.get("/api/v1/notifications/me", **op_hdr).status_code == 200
    assert api_client.get("/api/v1/operators/me/assignments", **op_hdr).status_code == 403

    # Reassign / reactivate mechanic -> regains full access incl. MECHANIC_ALERT
    api_client.force_authenticate(user=owner)
    assert (
        api_client.post(
            f"/api/v1/employees/{mechanic.pk}/status",
            {"status": "ACTIVE", "message": "Reinstated to workshop duties"},
            format="json",
        ).status_code
        == 200
    )
    api_client.force_authenticate(user=None)
    assert api_client.get("/api/v1/machines", **hdr).status_code == 200
    assert api_client.get("/api/v1/service-types", **hdr).status_code == 200
    restored_codes = {
        r["template_code"]
        for r in api_client.get("/api/v1/notifications/me", **hdr).json()["results"]
    }
    assert "MECHANIC_ALERT" in restored_codes
    assert "EMPLOYEE_STATUS" in restored_codes


@pytest.mark.django_db
def test_employee_leave_rbac_and_notification(api_client, roles_data):
    from apps.notifications.models import Outbox

    owner = roles_data["owner"]
    manager = roles_data["manager"]
    mechanic = roles_data["mechanic"]
    operator = roles_data["operator"]
    other_mgr = User.objects.create_user(
        phone="9876588055", name="Second Manager", role=Role.MANAGER
    )
    Operator.objects.create(user=operator, name=operator.name)

    leave_payload = {
        "start": "2026-12-25T08:00:00+05:30",
        "end": "2026-12-26T18:00:00+05:30",
        "reason": "Family festival",
    }

    # Manager CANNOT grant leave to another manager
    api_client.force_authenticate(user=manager)
    assert (
        api_client.post(
            f"/api/v1/employees/{other_mgr.pk}/leave", leave_payload, format="json"
        ).status_code
        == 403
    )

    # Manager CAN grant leave to operator and mechanic (sends EMPLOYEE_LEAVE notification)
    op_leave = api_client.post(
        f"/api/v1/employees/{operator.pk}/leave", leave_payload, format="json"
    )
    assert op_leave.status_code == 201
    assert op_leave.json()["replanned"] is True
    assert Outbox.objects.filter(phone=operator.phone, template_code="EMPLOYEE_LEAVE").count() == 1

    mech_leave = api_client.post(
        f"/api/v1/employees/{mechanic.pk}/leave", leave_payload, format="json"
    )
    assert mech_leave.status_code == 201
    assert Outbox.objects.filter(phone=mechanic.phone, template_code="EMPLOYEE_LEAVE").count() == 1

    # Owner CAN grant leave to manager
    api_client.force_authenticate(user=owner)
    mgr_leave = api_client.post(
        f"/api/v1/employees/{other_mgr.pk}/leave", leave_payload, format="json"
    )
    assert mgr_leave.status_code == 201
    assert Outbox.objects.filter(phone=other_mgr.phone, template_code="EMPLOYEE_LEAVE").count() == 1

    # Operator sees ONLY their own leave notification (not mechanic's or manager's)
    api_client.force_authenticate(user=operator)
    op_notifs = api_client.get("/api/v1/notifications/me").json()
    assert op_notifs["count"] == 1
    assert op_notifs["results"][0]["template_code"] == "EMPLOYEE_LEAVE"

    # Manager does NOT see operator's or second manager's private leave notification
    api_client.force_authenticate(user=manager)
    mgr_notifs = api_client.get("/api/v1/notifications/me").json()
    assert all(r["template_code"] != "EMPLOYEE_LEAVE" for r in mgr_notifs["results"])
