"""Unit tests for common helpers: money, phone masking, error envelopes, permissions."""

from __future__ import annotations

import logging
from decimal import Decimal

import pytest
from apps.common.errors import BusinessRuleError, SlotTakenError, ValidationFailed
from apps.common.logging import JsonFormatter, mask_phone, mask_phones_in_text
from apps.common.money import format_money, quantize_money
from apps.common.permissions import HasRole
from django.test import RequestFactory


class TestMoney:
    def test_round_half_up_two_places(self):
        assert quantize_money("1234.565") == Decimal("1234.57")
        assert quantize_money("1234.564") == Decimal("1234.56")
        assert quantize_money(Decimal("0.005")) == Decimal("0.01")

    def test_float_is_converted_via_str_not_binary(self):
        assert quantize_money(2.675) == Decimal("2.68")

    def test_format_money_is_string_with_two_places(self):
        assert format_money(1000) == "1000.00"
        assert isinstance(format_money("1234.5"), str)


class TestLoggingMasking:
    def test_mask_phone_matches_doc_example(self):
        assert mask_phone("9876543210") == "98XXXXXX10"

    def test_phone_masked_in_free_text(self):
        text = "Booking for farmer 9876543210 confirmed; alt 8123456789"
        masked = mask_phones_in_text(text)
        assert "9876543210" not in masked
        assert "8123456789" not in masked
        assert "98XXXXXX10" in masked
        assert "81XXXXXX89" in masked

    def test_secrets_masked(self):
        assert "hunter2" not in mask_phones_in_text("password=hunter2 token: abc")

    def test_json_formatter_masks_message_and_has_request_id(self):
        record = logging.LogRecord(
            "t", logging.INFO, __file__, 1, "OTP sent to 9876543210", (), None
        )
        record.request_id = "abc"
        payload = JsonFormatter().format(record)
        assert "9876543210" not in payload
        assert "98XXXXXX10" in payload
        assert '"request_id": "abc"' in payload


@pytest.mark.django_db
class TestPermissions:
    def test_has_role(self, rf: RequestFactory, owner, operator_user):
        view = object()
        owner_req = rf.get("/")
        owner_req.user = owner
        op_req = rf.get("/")
        op_req.user = operator_user
        assert HasRole("OWNER", "MANAGER").has_permission(owner_req, view) is True
        assert HasRole("OWNER", "MANAGER").has_permission(op_req, view) is False


class TestErrors:
    def test_validation_failed_fields(self):
        exc = ValidationFailed(fields={"phone": ["Enter a valid 10-digit mobile number."]})
        assert exc.status_code == 400
        assert exc.code == "VALIDATION_ERROR"
        assert exc.fields["phone"]

    def test_business_rule_has_rule_slug(self):
        exc = BusinessRuleError("OVERPAYMENT")
        assert exc.status_code == 422
        assert exc.extra["rule"] == "OVERPAYMENT"

    def test_slot_taken_is_409_with_alternatives(self):
        exc = SlotTakenError(alternatives=[{"machine": "TRC-02"}])
        assert exc.status_code == 409
        assert exc.code == "SLOT_TAKEN"
        assert exc.extra["alternatives"] == [{"machine": "TRC-02"}]
