"""T13 outbox/worker: transaction rollback leaves no row, templates fully filled (Hindi +
English fallback), retry backoff → DEAD after 5, SKIP LOCKED safe with 2 workers, hourly
scans idempotent, run_worker heartbeat, /outbox API."""

from __future__ import annotations

import threading
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import AppSetting
from apps.billing import services as billing_services
from apps.common.errors import ValidationFailed
from apps.notifications import selectors, templates, worker
from apps.notifications.models import Outbox
from apps.notifications.services import enqueue
from apps.operations.models import Job
from apps.tools import services as tool_services
from apps.tools.models import ToolItem
from django.core.management import call_command
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

CONTEXTS = {
    "BOOKING_CONFIRMED": {
        "farmer_name": "Kisan Ram",
        "token_no": 12,
        "service_name": "रोटावेटर",
        "date": "20-12-2026",
        "time": "07:00",
        "operator_name": "Ramesh",
        "operator_phone": "98XXXXXX21",
    },
    "BOOKING_WAITLISTED": {
        "farmer_name": "Kisan Ram",
        "token_no": 13,
        "position": 2,
        "eta_date": "22-12-2026",
    },
    "RAIN_RESCHEDULED": {
        "farmer_name": "Kisan Ram",
        "token_no": 13,
        "date": "23-12-2026",
        "time": "08:00",
    },
    "BREAKDOWN_DELAY": {
        "farmer_name": "Kisan Ram",
        "token_no": 13,
        "date": "23-12-2026",
    },
    "JOB_OTP": {"area": "3.00", "otp": "123456"},
    "BILL": {
        "farmer_name": "Kisan Ram",
        "invoice_no": "DAR-2026-000001",
        "date": "19-12-2026",
        "service_name": "रोटावेटर",
        "qty_text": "2.5 घंटे",
        "rate": "1000.00",
        "total": "2500.00",
        "balance_due": "1500.00",
        "due_date": "18-01-2027",
    },
    "STUBBLE_ADVICE": {"date": "24-12-2026"},
    "TOOL_OVERDUE": {
        "farmer_name": "Kisan Ram",
        "tool_name": "Battery Sprayer (SPR-01)",
        "due_date": "18-12-2026",
        "late_fee": "300.00",
    },
    "MECHANIC_ALERT": {
        "machine": "TRC-01",
        "description": "Service OVERDUE",
        "village": "Sanwer",
    },
    "REMINDER_1": {
        "farmer_name": "Kisan Ram",
        "invoice_no": "DAR-2026-000001",
        "balance_due": "1500.00",
        "due_date": "18-01-2027",
    },
    "REMINDER_2": {
        "farmer_name": "Kisan Ram",
        "invoice_no": "DAR-2026-000001",
        "balance_due": "1500.00",
        "due_date": "18-01-2027",
    },
    "REMINDER_3": {
        "farmer_name": "Kisan Ram",
        "invoice_no": "DAR-2026-000001",
        "balance_due": "1500.00",
        "due_date": "18-01-2027",
    },
    "QUEUE_POSITION": {
        "farmer_name": "Kisan Ram",
        "service_name": "Tractor + Rotavator",
        "position": 3,
        "token_no": 42,
        "village": "Sanwer",
        "eta_date": "22-12-2026",
    },
    "REPLAN_APPLIED": {
        "farmer_name": "Kisan Ram",
        "reason": "बारिश",
        "token_no": 42,
        "service_name": "Seed Drill",
        "date": "24-12-2026",
        "time": "8:00 AM",
    },
    "AREA_DISPUTE": {
        "token_no": 42,
        "claimed_acres": "3.00",
        "measured_acres": "4.00",
        "tolerance_pct": 10,
    },
    "EMPLOYEE_STATUS": {
        "employee_name": "Ravi Verma",
        "status_label": "SUSPENDED",
        "actor_name": "Rajesh Patidar",
        "message": "Please report to office before resuming shifts.",
    },
    "EMPLOYEE_LEAVE": {
        "employee_name": "Ravi Verma",
        "start_text": "21-12-2026 08:00 AM",
        "end_text": "22-12-2026 06:00 PM",
        "actor_name": "Rajesh Patidar",
        "reason": "Family function",
    },
}


# --------------------------------------------------------------------------- templates


def test_all_templates_have_both_languages_and_render_cleanly():
    assert set(templates.TEMPLATES) == set(templates.TEMPLATES_EN) == set(CONTEXTS)
    for code, context in CONTEXTS.items():
        hindi = templates.render(code, context)
        english = templates.render(code, context, lang="en")
        for text in (hindi, english):
            assert text.strip()
            assert "{" not in text and "}" not in text
            assert "http" not in text.lower()  # self-contained, no links
        assert hindi != english
        assert "{" in templates.TEMPLATES[code]
        # English fallback also works for an unknown language.
        assert templates.render(code, context, lang="fr") == hindi


def test_template_errors_are_validation_errors():
    with pytest.raises(ValidationFailed) as excinfo:
        templates.render("NO_SUCH_TEMPLATE", {})
    assert "template_code" in excinfo.value.fields
    context = dict(CONTEXTS["JOB_OTP"])
    context.pop("otp")
    with pytest.raises(ValidationFailed) as excinfo:
        templates.render("JOB_OTP", context)
    assert "payload" in excinfo.value.fields
    with pytest.raises(ValidationFailed) as excinfo:
        templates.render("JOB_OTP", {"area": "3", "otp": "{leftover}"})
    assert "payload" in excinfo.value.fields


# --------------------------------------------------------------------------- rollback + dedupe


def test_enqueue_rolled_back_with_caller_transaction(farmer):
    with pytest.raises(RuntimeError), transaction.atomic():
        enqueue(
            "JOB_OTP",
            farmer=farmer,
            payload={"area": "3.00", "otp": "123456"},
        )
        raise RuntimeError("business tx aborted")
    assert Outbox.objects.filter(farmer=farmer).count() == 0

    with transaction.atomic():
        row = enqueue(
            "JOB_OTP",
            farmer=farmer,
            payload={"area": "3.00", "otp": "123456"},
            dedupe_key="otp:test:1",
        )
    assert Outbox.objects.filter(pk=row.pk).exists()
    replay = enqueue(
        "JOB_OTP",
        farmer=farmer,
        payload={"area": "3.00", "otp": "654321"},
        dedupe_key="otp:test:1",
    )
    assert replay.pk == row.pk
    assert Outbox.objects.filter(dedupe_key="otp:test:1").count() == 1
    assert row.rendered_text == templates.render("JOB_OTP", {"area": "3.00", "otp": "123456"})


def test_enqueue_requires_phone_or_farmer():
    with pytest.raises(ValidationFailed) as excinfo:
        enqueue("STUBBLE_ADVICE", payload={"date": "24-12-2026"})
    assert "phone" in excinfo.value.fields


# --------------------------------------------------------------------------- worker retry/backoff


class FailingSender:
    def __init__(self):
        self.calls = 0

    def send(self, outbox):
        self.calls += 1
        raise ConnectionError("simulated delivery failure")


class RecordingSender:
    def __init__(self):
        self.sent_ids: list[int] = []
        self.lock = threading.Lock()

    def send(self, outbox):
        with self.lock:
            self.sent_ids.append(outbox.pk)


def test_retry_backoff_then_dead_after_five_attempts(farmer):
    row = enqueue("JOB_OTP", farmer=farmer, payload={"area": "3.00", "otp": "123456"})
    t0 = row.next_attempt_at
    sender = FailingSender()

    expected_waits = [
        timedelta(minutes=1),
        timedelta(minutes=5),
        timedelta(minutes=30),
        timedelta(minutes=30),
    ]
    now = t0
    for attempt, wait in enumerate(expected_waits, start=1):
        result = worker.process_outbox_batch(sender=sender, now=now, batch_size=10)
        assert result["failed"] == 1
        row.refresh_from_db()
        assert row.status == Outbox.Status.FAILED
        assert row.attempts == attempt
        assert row.next_attempt_at == now + wait
        # Not due yet: a second pass at the same instant does nothing.
        assert worker.process_outbox_batch(sender=sender, now=now)["processed"] == 0
        now = row.next_attempt_at

    result = worker.process_outbox_batch(sender=sender, now=now, batch_size=10)
    assert result["dead"] == 1
    row.refresh_from_db()
    assert row.status == Outbox.Status.DEAD
    assert row.attempts == 5
    assert sender.calls == 5
    assert worker.process_outbox_batch(sender=sender, now=now)["processed"] == 0


def test_success_sets_sent_at_and_attempts(farmer):
    row = enqueue("JOB_OTP", farmer=farmer, payload={"area": "3.00", "otp": "123456"})
    sender = RecordingSender()
    now = row.next_attempt_at + timedelta(seconds=1)
    result = worker.process_outbox_batch(sender=sender, now=now)
    assert result == {"processed": 1, "sent": 1, "failed": 0, "dead": 0}
    row.refresh_from_db()
    assert row.status == Outbox.Status.SENT
    assert row.sent_at == now
    assert row.attempts == 1
    assert sender.sent_ids == [row.pk]


def test_console_sender_is_default_and_succeeds(farmer, caplog):
    if "NOTIFICATION_SENDER" in __import__("os").environ:
        pytest.skip("custom sender configured")
    row = enqueue("JOB_OTP", farmer=farmer, payload={"area": "3.00", "otp": "123456"})
    result = worker.process_outbox_batch(now=row.next_attempt_at)
    assert result["sent"] == 1
    row.refresh_from_db()
    assert row.status == Outbox.Status.SENT


def test_two_workers_skip_locked_never_double_send(transactional_db, farmer):
    rows = [
        enqueue("JOB_OTP", farmer=farmer, payload={"area": "3.00", "otp": f"{i:06d}"})
        for i in range(8)
    ]
    ids = [row.pk for row in rows]
    now = max(row.next_attempt_at for row in rows)
    sender = RecordingSender()
    barrier = threading.Barrier(2)
    errors: list[str] = []

    def run():
        barrier.wait()
        try:
            worker.process_outbox(sender=sender, now=now, batch_size=1, max_batches=20)
        except Exception as exc:  # pragma: no cover - failure diagnostic path
            errors.append(repr(exc))
        finally:
            connection.close()

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert errors == []
    assert sorted(sender.sent_ids) == sorted(ids)
    assert len(sender.sent_ids) == len(set(sender.sent_ids)) == len(ids)
    assert Outbox.objects.filter(status=Outbox.Status.SENT, pk__in=ids).count() == len(ids)


def test_worker_retry_picks_failed_row_when_due(farmer):
    row = enqueue("JOB_OTP", farmer=farmer, payload={"area": "3.00", "otp": "123456"})
    now = row.next_attempt_at

    class FailOnce:
        def __init__(self):
            self.calls = 0

        def send(self, outbox):
            self.calls += 1
            if self.calls == 1:
                raise ConnectionError("first fails")

    sender = FailOnce()
    worker.process_outbox_batch(sender=sender, now=now)
    row.refresh_from_db()
    assert row.status == Outbox.Status.FAILED
    later = row.next_attempt_at
    worker.process_outbox_batch(sender=sender, now=later)
    row.refresh_from_db()
    assert row.status == Outbox.Status.SENT
    assert row.attempts == 2


# --------------------------------------------------------------------------- hourly scans


def _invoice(assignment_factory, farmer, owner, *, days_ago=0):
    assignment = assignment_factory()
    job = Job.objects.create(
        assignment=assignment,
        client_uuid=uuid.uuid4(),
        started_at=timezone.now(),
        ended_at=timezone.now(),
        start_hour_meter=Decimal("100.00"),
        end_hour_meter=Decimal("102.50"),
    )
    today = timezone.localdate()
    issue = today - timedelta(days=30 + days_ago)
    due = today - timedelta(days=days_ago)
    return billing_services.create_invoice_for_job(job, actor=owner, issue_date=issue, due_date=due)


def test_hourly_scans_are_idempotent_and_queue_all_three_kinds(
    farmer, manager, owner, tractor, assignment_factory
):
    # Service due: overdue tractor.
    tractor.service_interval_hours = Decimal("100.00")
    tractor.last_service_hours = Decimal("0.00")
    tractor.engine_hours = Decimal("130.00")
    tractor.save(update_fields=["service_interval_hours", "last_service_hours", "engine_hours"])

    # Overdue tool.
    tool = ToolItem.objects.create(
        asset_code="SPR-SCAN",
        tool_type="BATTERY_SPRAYER",
        deposit=Decimal("1000.00"),
        replacement_value=Decimal("2500.00"),
    )
    t0 = timezone.now()
    tool_services.checkout_tool(
        tool=tool,
        farmer=farmer,
        out_at=t0 - timedelta(days=3),
        due_at=t0 - timedelta(days=1),
        actor=manager,
    )
    # Invoice due today -> reminder level 1.
    invoice = _invoice(assignment_factory, farmer, owner)

    now = timezone.now()
    first = worker.run_hourly_scans(now=now)
    assert first["service_due"] == 1
    assert first["tools_overdue"] == 1
    assert first["invoice_reminders"] == 1
    assert Outbox.objects.filter(dedupe_key__startswith="service-due:").count() == 1
    assert Outbox.objects.filter(template_code="MECHANIC_ALERT").count() == 1
    assert Outbox.objects.filter(template_code="TOOL_OVERDUE").count() == 1
    assert (
        Outbox.objects.filter(
            dedupe_key=f"reminder:{invoice.pk}:1", template_code="REMINDER_1"
        ).count()
        == 1
    )
    service_msg = Outbox.objects.get(dedupe_key__startswith="service-due:")
    assert service_msg.template_code == "MECHANIC_ALERT"
    assert "TRC-01" in service_msg.rendered_text
    assert "{" not in service_msg.rendered_text

    second = worker.run_hourly_scans(now=now)
    assert second == {"service_due": 0, "tools_overdue": 0, "invoice_reminders": 0}
    assert Outbox.objects.filter(dedupe_key__startswith="service-due:").count() == 1
    assert Outbox.objects.filter(template_code="TOOL_OVERDUE").count() == 1
    assert Outbox.objects.filter(template_code="REMINDER_1").count() == 1


def test_run_worker_once_sends_and_writes_heartbeat(farmer):
    row = enqueue("JOB_OTP", farmer=farmer, payload={"area": "3.00", "otp": "123456"})
    row.next_attempt_at = timezone.now() - timedelta(seconds=1)
    row.save(update_fields=["next_attempt_at"])
    call_command("run_worker", "--once")
    row.refresh_from_db()
    assert row.status == Outbox.Status.SENT
    assert row.sent_at is not None
    heartbeat = AppSetting.objects.get(key="WORKER_HEARTBEAT")
    assert heartbeat.value


def test_run_worker_once_with_nothing_pending_still_heartbeats():
    call_command("run_worker", "--once")
    assert AppSetting.objects.filter(key="WORKER_HEARTBEAT").exists()


# --------------------------------------------------------------------------- API


@pytest.fixture
def manager_client(manager):
    client = APIClient()
    client.force_authenticate(user=manager)
    return client


def test_outbox_api_list_filter_mark_sent_retry(manager_client, farmer, owner):
    pending = enqueue(
        "REMINDER_1",
        farmer=farmer,
        payload=CONTEXTS["REMINDER_1"],
        dedupe_key="reminder:test:1",
    )
    dead = enqueue("JOB_OTP", farmer=farmer, payload={"area": "3.00", "otp": "123456"})
    dead.status = Outbox.Status.DEAD
    dead.attempts = 5
    dead.save(update_fields=["status", "attempts"])

    listing = manager_client.get("/api/v1/outbox")
    assert listing.status_code == 200
    body = listing.json()
    assert body["count"] == 2
    row = next(item for item in body["results"] if item["message_id"] == pending.pk)
    assert row["phone"] == farmer.phone
    assert row["wa_url"].startswith("https://wa.me/91")
    assert "text=" in row["wa_url"]
    assert row["farmer"]["name"] == farmer.name

    only_dead = manager_client.get("/api/v1/outbox?status=DEAD").json()
    assert [item["message_id"] for item in only_dead["results"]] == [dead.pk]
    assert manager_client.get("/api/v1/outbox?status=NOPE").status_code == 400
    by_template = manager_client.get("/api/v1/outbox?template_code=REMINDER_1").json()
    assert by_template["count"] == 1

    marked = manager_client.post(f"/api/v1/outbox/{pending.pk}/mark-sent", {}, format="json")
    assert marked.status_code == 200
    assert marked.json()["status"] == "SENT"
    assert marked.json()["sent_at"] is not None
    replay = manager_client.post(f"/api/v1/outbox/{pending.pk}/mark-sent", {}, format="json")
    assert replay.status_code == 200
    assert replay.json()["sent_at"] == marked.json()["sent_at"]

    # Cannot retry an already-sent message.
    sent_retry = manager_client.post(f"/api/v1/outbox/{pending.pk}/retry")
    assert sent_retry.status_code == 422
    assert sent_retry.json()["error"]["rule"] == "ALREADY_SENT"

    retried = manager_client.post(f"/api/v1/outbox/{dead.pk}/retry")
    assert retried.status_code == 200
    retry_body = retried.json()
    assert retry_body["status"] == "PENDING"
    assert retry_body["attempts"] == 0
    assert retry_body["next_attempt_at"] is not None
    assert manager_client.post("/api/v1/outbox/999999/mark-sent").status_code == 404
    assert manager_client.post("/api/v1/outbox/999999/retry").status_code == 404


def test_outbox_api_permissions(operator_user, farmer):
    enqueue("JOB_OTP", farmer=farmer, payload={"area": "3.00", "otp": "123456"})
    operator_client = APIClient()
    operator_client.force_authenticate(user=operator_user)
    assert operator_client.get("/api/v1/outbox").status_code == 403
    assert operator_client.post("/api/v1/outbox/1/mark-sent").status_code == 403
    assert APIClient().get("/api/v1/outbox").status_code == 401


def test_wa_url_builder_normalizes_phone_and_encodes_text():
    url = selectors.build_wa_url("9876543210", "नमस्ते किसान\nबिल ₹500")
    assert url.startswith("https://wa.me/919876543210?text=")
    assert " " not in url
    assert "%E0%A4%A8" in url  # Hindi text URL-encoded
    assert selectors.build_wa_url("919876543210", "hi").startswith(
        "https://wa.me/919876543210?text="
    )
