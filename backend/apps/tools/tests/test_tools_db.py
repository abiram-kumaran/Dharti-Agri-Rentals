"""T6 DB half: one open checkout per tool (partial unique), date checks."""

from __future__ import annotations

from datetime import timedelta

import pytest
from apps.tools.models import ToolCheckout, ToolItem
from django.db import IntegrityError, transaction
from django.utils import timezone

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool(db) -> ToolItem:
    return ToolItem.objects.create(
        asset_code="SPR-001", tool_type="BATTERY_SPRAYER", deposit="1000.00"
    )


@pytest.fixture
def checkout_factory(db, tool, farmer, operator_user):
    def make(**overrides):
        out_at = overrides.pop("out_at", timezone.now())
        defaults = {
            "tool": tool,
            "farmer": farmer,
            "out_at": out_at,
            "due_at": out_at + timedelta(days=2),
            "out_condition": "GOOD",
            "deposit_held": "1000.00",
            "checked_out_by": operator_user,
        }
        defaults.update(overrides)
        return ToolCheckout.objects.create(**defaults)

    return make


class TestOpenCheckoutPartialUnique:
    def test_second_open_checkout_blocked_by_db(self, checkout_factory, farmer, operator_user):
        checkout_factory()
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            checkout_factory()
        assert "one_open_checkout_per_tool" in str(excinfo.value)

    def test_after_return_a_new_checkout_is_allowed(self, checkout_factory):
        first = checkout_factory()
        first.in_at = timezone.now()
        first.in_condition = "GOOD"
        first.save(update_fields=["in_at", "in_condition"])
        second = checkout_factory()
        assert second.pk and second.in_at is None

    def test_two_tools_can_both_be_out(self, checkout_factory, tool, farmer, operator_user):
        other = ToolItem.objects.create(asset_code="SPR-002", tool_type="BATTERY_SPRAYER")
        checkout_factory()
        second = checkout_factory(tool=other)
        assert ToolCheckout.objects.filter(in_at__isnull=True).count() == 2
        assert second.pk


class TestCheckoutChecks:
    def test_due_at_must_be_after_out_at(self, checkout_factory):
        now = timezone.now()
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            checkout_factory(out_at=now, due_at=now)
        assert "toolcheckout_due_after_out" in str(excinfo.value)

    def test_deposit_non_negative(self, checkout_factory):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            checkout_factory(deposit_held="-1.00")
        assert "toolcheckout_deposit_gte_0" in str(excinfo.value)

    def test_tool_deposit_default_matches_config(self, db):
        t = ToolItem.objects.create(asset_code="PMP-001", tool_type="WATER_PUMP")
        assert t.deposit == 1000
