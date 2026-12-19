"""T6 tools: checkout/return settlement, deposit lifecycle, overdue board and blocking."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest
from apps.billing.models import Invoice, LedgerAccount, LedgerEntry, Payment
from apps.common.errors import BusinessRuleError, ValidationFailed
from apps.notifications.models import Outbox
from apps.tools import selectors, services
from apps.tools.models import Condition, ToolCheckout, ToolItem
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool(db):
    return ToolItem.objects.create(
        asset_code="SPR-001",
        tool_type="BATTERY_SPRAYER",
        deposit=Decimal("1000.00"),
        replacement_value=Decimal("2500.00"),
    )


@pytest.fixture
def tool_b(db):
    return ToolItem.objects.create(
        asset_code="PMP-001",
        tool_type="WATER_PUMP",
        deposit=Decimal("1000.00"),
    )


def _checkout(tool, farmer, manager, *, out_at=None, days=2):
    out_at = out_at or timezone.now()
    return services.checkout_tool(
        tool=tool,
        farmer=farmer,
        out_at=out_at,
        due_at=out_at + timedelta(days=days),
        out_condition=Condition.GOOD,
        actor=manager,
    )


def _ledger_sum(farmer, account):
    rows = LedgerEntry.objects.filter(farmer=farmer, account=account).values_list(
        "amount", flat=True
    )
    return sum((Decimal(str(x)) for x in rows), Decimal("0.00"))


def test_checkout_deposit_ledger_and_double_checkout_blocked(tool, farmer, manager):
    checkout = _checkout(tool, farmer, manager)
    tool.refresh_from_db()
    assert tool.status == ToolItem.Status.CHECKED_OUT
    assert checkout.deposit_held == Decimal("1000.00")
    assert (
        LedgerEntry.objects.filter(
            farmer=farmer, account=LedgerAccount.DEPOSIT, entry_type="DEPOSIT_RECEIVED", amount=1000
        ).count()
        == 1
    )

    with pytest.raises(BusinessRuleError) as excinfo:
        _checkout(tool, farmer, manager)
    assert excinfo.value.extra.get("rule") == "TOOL_ALREADY_OUT"

    retired = ToolItem.objects.create(
        asset_code="SPR-009", tool_type="BATTERY_SPRAYER", status="RETIRED"
    )
    with pytest.raises(BusinessRuleError) as excinfo:
        _checkout(retired, farmer, manager)
    assert excinfo.value.extra.get("rule") == "TOOL_UNAVAILABLE"


def test_checkout_due_must_be_after_out(tool, farmer, manager):
    now = timezone.now()
    with pytest.raises(ValidationFailed) as excinfo:
        services.checkout_tool(
            tool=tool,
            farmer=farmer,
            out_at=now,
            due_at=now,
            actor=manager,
        )
    assert "due_at" in excinfo.value.fields


def test_concurrent_double_checkout_only_one_wins(tool, farmer, manager, transactional_db):
    now = timezone.now()
    barrier = threading.Barrier(2)
    results: list[str] = []
    lock = threading.Lock()

    def attempt():
        barrier.wait()
        try:
            services.checkout_tool(
                tool=tool.pk,
                farmer=farmer.pk,
                out_at=now,
                due_at=now + timedelta(days=2),
                actor=manager,
            )
            outcome = "ok"
        except BusinessRuleError as exc:
            outcome = exc.extra.get("rule", "err")
        finally:
            connection.close()
        with lock:
            results.append(outcome)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: attempt(), range(2)))
    assert results.count("ok") == 1
    assert results.count("TOOL_ALREADY_OUT") == 1
    assert ToolCheckout.objects.filter(tool=tool, in_at__isnull=True).count() == 1


def test_late_only_settlement(tool, farmer, manager):
    t0 = timezone.now()
    checkout = _checkout(tool, farmer, manager, out_at=t0, days=2)
    returned_at = t0 + timedelta(days=4)  # 2 days past due; booked period 2 days
    services.return_tool(
        checkout=checkout,
        in_condition=Condition.GOOD,
        in_at=returned_at,
        actor=manager,
    )
    checkout.refresh_from_db()
    assert checkout.days_late == 2
    assert checkout.late_fee == Decimal("600.00")
    assert checkout.damage_charge == Decimal("0.00")
    assert checkout.refund_amount == Decimal("1000.00")
    tool.refresh_from_db()
    assert tool.status == ToolItem.Status.IN_STORE
    invoice = Invoice.objects.get(checkout=checkout)
    assert invoice.total == Decimal("1200.00")  # 2 days rental 600 + 2 days late 600
    assert invoice.lines.count() == 2
    assert invoice.status == Invoice.Status.UNPAID
    assert _ledger_sum(farmer, LedgerAccount.DUES) == Decimal("1200.00")
    assert _ledger_sum(farmer, LedgerAccount.DEPOSIT) == Decimal("0.00")


def test_return_at_due_time_has_zero_late_fee(tool, farmer, manager):
    t0 = timezone.now()
    checkout = _checkout(tool, farmer, manager, out_at=t0, days=1)
    services.return_tool(
        checkout=checkout,
        in_condition=Condition.MINOR_WEAR,
        in_at=t0 + timedelta(days=1),
        actor=manager,
    )
    checkout.refresh_from_db()
    assert checkout.days_late == 0
    assert checkout.late_fee == Decimal("0.00")
    invoice = Invoice.objects.get(checkout=checkout)
    assert invoice.total == Decimal("300.00")
    assert invoice.lines.count() == 1
    assert _ledger_sum(farmer, LedgerAccount.DEPOSIT) == Decimal("0.00")


def test_damage_less_than_deposit(tool, farmer, manager):
    t0 = timezone.now()
    checkout = _checkout(tool, farmer, manager, out_at=t0, days=1)
    services.return_tool(
        checkout=checkout,
        in_condition=Condition.DAMAGED,
        in_at=t0 + timedelta(days=1),
        damage_charge=Decimal("400.00"),
        actor=manager,
    )
    checkout.refresh_from_db()
    assert checkout.damage_charge == Decimal("400.00")
    assert checkout.refund_amount == Decimal("600.00")
    tool.refresh_from_db()
    assert tool.status == ToolItem.Status.UNDER_REPAIR
    invoice = Invoice.objects.get(checkout=checkout)
    assert invoice.total == Decimal("700.00")  # 300 rental + 400 damage
    payment = Payment.objects.get(invoice=invoice)
    assert payment.method == Payment.Method.DEPOSIT
    assert payment.amount == Decimal("400.00")
    assert invoice.balance_due == Decimal("300.00")
    assert invoice.status == Invoice.Status.PARTIAL
    assert _ledger_sum(farmer, LedgerAccount.DEPOSIT) == Decimal("0.00")
    assert _ledger_sum(farmer, LedgerAccount.DUES) == Decimal("300.00")


def test_damage_more_than_deposit_keeps_shortfall_as_dues(tool, farmer, manager):
    t0 = timezone.now()
    checkout = _checkout(tool, farmer, manager, out_at=t0, days=1)
    services.return_tool(
        checkout=checkout,
        in_condition=Condition.DAMAGED,
        in_at=t0 + timedelta(days=1),
        damage_charge=Decimal("1500.00"),
        actor=manager,
    )
    checkout.refresh_from_db()
    assert checkout.refund_amount == Decimal("0.00")
    invoice = Invoice.objects.get(checkout=checkout)
    assert invoice.total == Decimal("1800.00")  # 300 rental + 1500 damage
    payment = Payment.objects.get(invoice=invoice)
    assert payment.amount == Decimal("1000.00")
    assert invoice.balance_due == Decimal("800.00")
    assert invoice.status == Invoice.Status.PARTIAL
    assert _ledger_sum(farmer, LedgerAccount.DEPOSIT) == Decimal("0.00")
    assert _ledger_sum(farmer, LedgerAccount.DUES) == Decimal("800.00")
    assert services.settlement_for(checkout)["shortfall"] == "500.00"


def test_lost_tool_uses_replacement_value_and_retires(tool, farmer, manager):
    tool.replacement_value = None  # fall back to configured TOOL_REPLACEMENT_VALUE (2500)
    tool.save(update_fields=["replacement_value"])
    t0 = timezone.now()
    checkout = _checkout(tool, farmer, manager, out_at=t0, days=1)
    services.return_tool(
        checkout=checkout,
        in_condition=Condition.LOST,
        in_at=t0 + timedelta(days=1),
        actor=manager,
    )
    checkout.refresh_from_db()
    assert checkout.damage_charge == Decimal("2500.00")
    assert checkout.refund_amount == Decimal("0.00")
    tool.refresh_from_db()
    assert tool.status == ToolItem.Status.RETIRED
    invoice = Invoice.objects.get(checkout=checkout)
    assert invoice.total == Decimal("2800.00")
    assert invoice.balance_due == Decimal("1800.00")


def test_return_is_idempotent(tool, farmer, manager):
    t0 = timezone.now()
    checkout = _checkout(tool, farmer, manager, out_at=t0, days=1)
    services.return_tool(
        checkout=checkout,
        in_condition=Condition.GOOD,
        in_at=t0 + timedelta(days=1),
        actor=manager,
    )
    services.return_tool(
        checkout=checkout,
        in_condition=Condition.DAMAGED,
        in_at=t0 + timedelta(days=2),
        damage_charge=Decimal("999.00"),
        actor=manager,
    )
    checkout.refresh_from_db()
    assert checkout.in_condition == Condition.GOOD
    assert Invoice.objects.filter(checkout=checkout).count() == 1
    assert Payment.objects.count() == 0
    assert checkout.damage_charge == Decimal("0.00")


def test_overdue_checkout_blocks_new_checkout_unless_staff_override(
    tool, tool_b, farmer, manager, operator_user
):
    now = timezone.now()
    # Tool A went out 3 days ago and was due 1 day ago -> overdue open checkout.
    _checkout(tool, farmer, manager, out_at=now - timedelta(days=3), days=2)
    with pytest.raises(BusinessRuleError) as excinfo:
        _checkout(tool_b, farmer, manager)
    assert excinfo.value.extra.get("rule") == "TOOL_OVERDUE_PENDING"

    with pytest.raises(ValidationFailed):
        services.checkout_tool(
            tool=tool_b,
            farmer=farmer,
            due_at=now + timedelta(days=2),
            override_reason="Farmer is a known good customer",
            actor=operator_user,
        )
    with pytest.raises(ValidationFailed) as excinfo:
        services.checkout_tool(
            tool=tool_b,
            farmer=farmer,
            due_at=now + timedelta(days=2),
            override_reason="short",
            actor=manager,
        )
    assert "override_reason" in excinfo.value.fields

    overridden = services.checkout_tool(
        tool=tool_b,
        farmer=farmer,
        due_at=now + timedelta(days=2),
        override_reason="Sarpanch guaranteed the return tomorrow",
        actor=manager,
    )
    assert overridden.pk
    assert ToolCheckout.objects.filter(farmer=farmer, in_at__isnull=True).count() == 2


def test_unpaid_dues_limit_blocks_checkout(tool, farmer, manager):
    LedgerEntry.objects.create(
        farmer=farmer,
        account=LedgerAccount.DUES,
        entry_type="INVOICE",
        amount=Decimal("2500.00"),
        ref_type="test",
        ref_id="1",
    )
    now = timezone.now()
    with pytest.raises(BusinessRuleError) as excinfo:
        services.checkout_tool(
            tool=tool, farmer=farmer, due_at=now + timedelta(days=1), actor=manager
        )
    assert excinfo.value.extra.get("rule") == "TOOL_DUES_LIMIT"

    checkout = services.checkout_tool(
        tool=tool,
        farmer=farmer,
        due_at=now + timedelta(days=1),
        override_reason="Owner approved extra dues for this farmer",
        actor=manager,
    )
    assert checkout.pk


def test_overdue_board_and_daily_reminder_dedupe(tool, farmer, manager):
    now = timezone.now()
    checkout = _checkout(tool, farmer, manager, out_at=now - timedelta(days=2), days=1)
    moment = now
    board = selectors.overdue_board(now=moment)
    assert len(board) == 1
    row = board[0]
    assert row["tool"]["asset_code"] == "SPR-001"
    assert row["farmer"]["name"] == farmer.name
    assert row["village"] == farmer.village.name
    assert row["days_late"] == 1
    assert services.send_overdue_reminders(now=moment) == 1
    assert services.send_overdue_reminders(now=moment) == 0  # same IST day dedupe
    next_day = moment + timedelta(days=1)
    assert services.send_overdue_reminders(now=next_day) == 1
    outbox = Outbox.objects.filter(template_code="TOOL_OVERDUE")
    assert outbox.count() == 2
    assert "SPR-001" in outbox.first().rendered_text
    assert checkout.due_at.astimezone(timezone.get_current_timezone()).strftime("%d-%m-%Y") in (
        outbox.first().rendered_text
    )


def test_tools_api_flow_and_permissions(tool, farmer, manager, operator_user):
    staff = APIClient()
    staff.force_authenticate(user=manager)
    op = APIClient()
    op.force_authenticate(user=operator_user)

    listing = staff.get("/api/v1/tools")
    assert listing.status_code == 200
    assert listing.json()["count"] == 1
    assert op.get("/api/v1/tools").status_code == 403

    now = timezone.now()
    payload = {
        "farmer_id": farmer.pk,
        "out_at": (now - timedelta(days=2)).isoformat(),
        "due_at": (now - timedelta(hours=1)).isoformat(),
        "out_condition": "GOOD",
    }
    denied = op.post(f"/api/v1/tools/{tool.pk}/checkout", payload, format="json")
    assert denied.status_code == 403
    resp = staff.post(f"/api/v1/tools/{tool.pk}/checkout", payload, format="json")
    assert resp.status_code == 201
    checkout_id = resp.json()["id"]
    assert resp.json()["deposit_held"] == "1000.00"
    tool.refresh_from_db()
    assert tool.status == ToolItem.Status.CHECKED_OUT

    overdue = staff.get("/api/v1/tool-checkouts?overdue=true")
    assert overdue.status_code == 200
    assert overdue.json()["count"] == 1
    assert overdue.json()["results"][0]["tool"]["asset_code"] == "SPR-001"
    assert overdue.json()["results"][0]["days_late"] == 1

    board = staff.get("/api/v1/tool-checkouts/overdue")
    assert board.status_code == 200
    assert board.json()["overdue"][0]["days_late"] == 1

    ret = staff.post(
        f"/api/v1/tool-checkouts/{checkout_id}/return",
        {"in_condition": "DAMAGED", "damage_charge": "400.00"},
        format="json",
    )
    assert ret.status_code == 200
    body = ret.json()
    assert body["invoice"]["total"] == "1300.00"  # 600 rental + 300 late + 400 damage
    assert body["settlement"]["refund"] == "600.00"
    assert body["invoice"]["balance_due"] == "900.00"
    assert (
        op.post(
            f"/api/v1/tool-checkouts/{checkout_id}/return",
            {"in_condition": "GOOD"},
            format="json",
        ).status_code
        == 403
    )
