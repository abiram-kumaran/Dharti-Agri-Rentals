"""Auth, health, settings and audit API tests (F12, docs/05)."""

from __future__ import annotations

import pytest
from apps.accounts.defaults import DEFAULT_SETTINGS
from apps.accounts.models import AppSetting, AuditLog, User
from apps.common.audit import audit
from django.urls import reverse

pytestmark = pytest.mark.django_db


class TestLogin:
    def test_login_returns_jwt_for_owner(self, api_client, owner):
        resp = api_client.post(
            "/api/v1/auth/login", {"phone": "9876500001", "password": "demo1234"}, format="json"
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["access"] and body["refresh"]
        assert body["user"]["role"] == "OWNER"
        assert body["user"]["phone"] == "9876500001"
        assert "X-Request-ID" in resp.headers

    def test_wrong_password_is_401_in_standard_envelope(self, api_client, owner):
        resp = api_client.post(
            "/api/v1/auth/login", {"phone": "9876500001", "password": "wrong"}, format="json"
        )
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "UNAUTHENTICATED"

    def test_login_validation_error_has_field_errors(self, api_client, owner):
        resp = api_client.post("/api/v1/auth/login", {"phone": "9876500001"}, format="json")
        assert resp.status_code == 400
        error = resp.json()["error"]
        assert error["code"] == "VALIDATION_ERROR"
        assert "password" in error["fields"]

    def test_me_requires_bearer_and_returns_user(self, api_client, owner):
        anon = api_client.get("/api/v1/auth/me")
        assert anon.status_code == 401
        assert anon.json()["error"]["code"] == "UNAUTHENTICATED"

        token = api_client.post(
            "/api/v1/auth/login", {"phone": "9876500001", "password": "demo1234"}, format="json"
        ).json()["access"]
        resp = api_client.get("/api/v1/auth/me", HTTP_AUTHORIZATION=f"Bearer {token}")
        assert resp.status_code == 200
        assert resp.json()["name"] == "Rajesh Patidar"

    def test_refresh_returns_new_access(self, api_client, owner):
        refresh = api_client.post(
            "/api/v1/auth/login", {"phone": "9876500001", "password": "demo1234"}, format="json"
        ).json()["refresh"]
        resp = api_client.post("/api/v1/auth/refresh", {"refresh": refresh}, format="json")
        assert resp.status_code == 200
        assert resp.json()["access"]

    def test_inactive_user_cannot_login(self, api_client, owner):
        owner.is_active = False
        owner.save(update_fields=["is_active"])
        resp = api_client.post(
            "/api/v1/auth/login", {"phone": "9876500001", "password": "demo1234"}, format="json"
        )
        assert resp.status_code == 401

    def test_password_hashed_with_argon2_by_default(self, settings):
        from config.settings import base

        assert base.PASSWORD_HASHERS[0] == "django.contrib.auth.hashers.Argon2PasswordHasher"

    def test_login_throttle_scoped_per_ip_and_phone(self, api_client, owner, manager):
        for _ in range(5):
            r = api_client.post(
                "/api/v1/auth/login", {"phone": "9876500001", "password": "wrong"}, format="json"
            )
            assert r.status_code == 401
        blocked = api_client.post(
            "/api/v1/auth/login", {"phone": "9876500001", "password": "wrong"}, format="json"
        )
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "THROTTLED"
        # Different phone from the same IP is NOT locked out.
        other = api_client.post(
            "/api/v1/auth/login", {"phone": "9876500002", "password": "demo1234"}, format="json"
        )
        assert other.status_code == 200

    @pytest.mark.parametrize(
        "payload",
        [
            {"phone": "' OR 1=1--", "password": "x"},
            {"phone": "<script>alert(1)</script>", "password": "x"},
            {"phone": "", "password": ""},
            {"phone": "   ", "password": "   "},
            {"phone": "9876500001", "password": "a" * 5000},
        ],
    )
    def test_login_rejects_malicious_or_empty_inputs(self, api_client, owner, payload):
        r = api_client.post("/api/v1/auth/login", payload, format="json")
        assert r.status_code in (400, 401)
        assert "error" in r.json()
        assert "Traceback" not in r.content.decode()


class TestHealth:
    def test_health_ok_with_db_and_request_id(self, api_client):
        resp = api_client.get("/api/v1/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["db"] == "ok"
        assert "worker_last_seen" in body
        assert resp.headers["X-Request-ID"]

    def test_health_echoes_valid_request_id(self, api_client):
        rid = "11111111-2222-3333-4444-555555555555"
        resp = api_client.get("/api/v1/health", HTTP_X_REQUEST_ID=rid)
        assert resp.headers["X-Request-ID"] == rid


class TestSettings:
    def test_defaults_seeded_by_migration(self):
        assert AppSetting.objects.count() == len(DEFAULT_SETTINGS)
        hard_stop = AppSetting.objects.get(key="SERVICE_HARD_STOP_EXTRA_HOURS")
        assert hard_stop.value == 100

    def test_owner_can_update_setting_and_it_is_audited(self, api_client, owner):
        api_client.force_authenticate(owner)
        resp = api_client.patch("/api/v1/settings", {"HANDLING_BUFFER_MIN": 45}, format="json")
        assert resp.status_code == 200
        assert resp.json()["updated"] == {"HANDLING_BUFFER_MIN": 45}
        assert AppSetting.objects.get(key="HANDLING_BUFFER_MIN").value == 45
        log = AuditLog.objects.get(entity="AppSetting", action="UPDATE")
        assert log.actor == owner
        assert log.before["HANDLING_BUFFER_MIN"] == 30
        assert log.after["HANDLING_BUFFER_MIN"] == 45

    def test_manager_cannot_update_settings(self, api_client, manager):
        api_client.force_authenticate(manager)
        resp = api_client.patch("/api/v1/settings", {"HANDLING_BUFFER_MIN": 45}, format="json")
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "FORBIDDEN"

    def test_unknown_setting_key_rejected_with_field_error(self, api_client, owner):
        api_client.force_authenticate(owner)
        resp = api_client.patch("/api/v1/settings", {"NOPE": 1}, format="json")
        assert resp.status_code == 400
        assert "NOPE" in resp.json()["error"]["fields"]

    def test_audit_log_endpoint_owner_only(self, api_client, owner, manager):
        api_client.force_authenticate(owner)
        audit(owner, "Booking", 1, "CREATE", after={"status": "REQUESTED"})
        resp = api_client.get("/api/v1/audit-log?entity=Booking&id=1")
        assert resp.status_code == 200
        assert resp.json()["count"] == 1
        api_client.force_authenticate(manager)
        assert api_client.get("/api/v1/audit-log").status_code == 403


class TestUserModel:
    def test_phone_is_username_field(self):
        assert User.USERNAME_FIELD == "phone"

    def test_db_rejects_invalid_phone(self):
        from django.db import IntegrityError, transaction

        with pytest.raises(IntegrityError), transaction.atomic():
            User.objects.create(phone="12345", name="Bad Phone", role="OPERATOR")

    def test_audit_helper_records_request_id(self, owner):
        row = audit(
            owner,
            "Farmer",
            "9",
            "UPDATE",
            before={"name": "A"},
            after={"name": "B"},
            reason="corrected spelling",
            request_id="11111111-2222-3333-4444-555555555555",
        )
        assert row.actor == owner
        assert str(row.request_id) == "11111111-2222-3333-4444-555555555555"
        assert reverse("audit-log")
