"""Tests for PE Phase 1 foundations: feature flags, auditlog immutability, draft templates."""

from __future__ import annotations

import pytest
from apps.accounts.features import FEATURE_FLAG_NAMES, get_feature_flags, is_feature_enabled
from apps.common.audit import audit
from apps.notifications import templates
from django.db import DatabaseError, connection, transaction


def test_feature_flags_default_off():
    flags = get_feature_flags()
    assert set(flags.keys()) == set(FEATURE_FLAG_NAMES)
    assert all(v is False for v in flags.values())
    assert is_feature_enabled("FEATURE_CAPACITY_PLANNER") is False


def test_feature_flags_unknown_raises():
    with pytest.raises(ValueError, match="Unknown feature flag"):
        is_feature_enabled("FEATURE_DOES_NOT_EXIST")


@pytest.mark.django_db
def test_features_endpoint_returns_defaults(api_client):
    resp = api_client.get("/api/v1/features")
    assert resp.status_code == 200
    data = resp.json()
    for name in FEATURE_FLAG_NAMES:
        assert data[name] is False


@pytest.mark.django_db
def test_auditlog_immutable_trigger_blocks_update_and_delete():
    row = audit(None, "test_entity", "1", "CREATE", after={"ok": True}, reason="test trigger")
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cur:
        cur.execute("UPDATE accounts_auditlog SET action = 'TAMPERED' WHERE id = %s", [row.pk])
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cur:
        cur.execute("DELETE FROM accounts_auditlog WHERE id = %s", [row.pk])


def test_new_draft_templates_render_both_languages():
    cases = [
        (
            "QUEUE_POSITION",
            {
                "farmer_name": "Ramesh",
                "service_name": "Tractor + Rotavator",
                "position": 3,
                "token_no": 42,
                "village": "Sanwer",
                "eta_date": "22-12-2026",
            },
        ),
        (
            "REPLAN_APPLIED",
            {
                "farmer_name": "Ramesh",
                "reason": "बारिश",
                "token_no": 42,
                "service_name": "Seed Drill",
                "date": "24-12-2026",
                "time": "8:00 AM",
            },
        ),
        (
            "AREA_DISPUTE",
            {
                "token_no": 42,
                "claimed_acres": "3.00",
                "measured_acres": "4.00",
                "tolerance_pct": 10,
            },
        ),
    ]
    for code, ctx in cases:
        for lang in ("hi", "en"):
            text = templates.render(code, ctx, lang=lang)
            assert text and "{" not in text and "}" not in text
