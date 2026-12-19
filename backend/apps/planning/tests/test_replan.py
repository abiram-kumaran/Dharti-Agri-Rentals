"""Tests for PE Phase 4: F5 Rain-out & Breakdown Re-plan."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import Role, User
from apps.catalog.models import Machine, Operator, ServiceType
from apps.common.errors import BusinessRuleError
from apps.farmers.models import Farmer, Field, Village
from apps.notifications.models import Outbox
from apps.planning import replan
from apps.planning.models import ReplanProposal
from apps.scheduling.allocator import ZONE
from apps.scheduling.models import Assignment, Booking
from apps.scheduling.services import confirm_assignment
from django.utils import timezone


@pytest.fixture
def replan_data(db):
    owner = User.objects.create_user(phone="9876533001", name="Replan Owner", role=Role.OWNER)
    v = Village.objects.create(name="RainVille", district="Indore")
    f1 = Farmer.objects.create(name="Kisan Rain 1", phone="9876533002", village=v)
    f2 = Farmer.objects.create(name="Kisan Rain 2", phone="9876533003", village=v)
    fld1 = Field.objects.create(farmer=f1, village=v, label="R1", area_acres=Decimal("2.00"))
    fld2 = Field.objects.create(farmer=f2, village=v, label="R2", area_acres=Decimal("2.00"))
    svc = ServiceType.objects.create(
        code=ServiceType.Code.TRACTOR_ROTAVATOR,
        name="Tractor + Rotavator",
        name_hi="ट्रैक्टर + रोटावेटर",
        pricing_unit=ServiceType.PricingUnit.HOUR,
        base_rate=Decimal("1000.00"),
        implement_type=ServiceType.ImplementType.ROTAVATOR,
        est_acres_per_hour=Decimal("1.000"),
    )
    t1 = Machine.objects.create(
        asset_code="RP-T1",
        kind=Machine.Kind.POWER_UNIT,
        machine_type=Machine.MachineType.TRACTOR,
        home_village=v,
    )
    r1 = Machine.objects.create(
        asset_code="RP-R1",
        kind=Machine.Kind.IMPLEMENT,
        machine_type=Machine.MachineType.ROTAVATOR,
        home_village=v,
    )
    op = Operator.objects.create(name="RP Op", hourly_wage=Decimal("100.00"), home_village=v)

    day = (timezone.now().astimezone(ZONE) + timedelta(days=2)).date()
    ws = datetime.combine(day, time(8, 0), tzinfo=ZONE)
    we = datetime.combine(day, time(18, 0), tzinfo=ZONE)
    q1 = timezone.now() - timedelta(hours=4)
    q2 = timezone.now() - timedelta(hours=2)
    b1 = Booking.objects.create(
        farmer=f1,
        field=fld1,
        service_type=svc,
        window_start=ws,
        window_end=we,
        est_hours=Decimal("2.0"),
        queue_ts=q1,
    )
    b2 = Booking.objects.create(
        farmer=f2,
        field=fld2,
        service_type=svc,
        window_start=ws,
        window_end=we,
        est_hours=Decimal("2.0"),
        queue_ts=q2,
    )
    a1 = confirm_assignment(
        booking=b1,
        machine=t1,
        implement=r1,
        operator=op,
        work_start=ws,
        work_end=ws + timedelta(hours=2),
        actor=owner,
    )
    a2 = confirm_assignment(
        booking=b2,
        machine=t1,
        implement=r1,
        operator=op,
        work_start=ws + timedelta(hours=3),
        work_end=ws + timedelta(hours=5),
        actor=owner,
    )
    return {
        "owner": owner,
        "village": v,
        "t1": t1,
        "b1": b1,
        "b2": b2,
        "a1": a1,
        "a2": a2,
        "ws": ws,
        "we": we,
        "q1": q1,
        "q2": q2,
    }


@pytest.mark.django_db
def test_replan_flag_off_blocked(api_client, replan_data, settings):
    settings.FEATURE_REPLAN = False
    api_client.force_authenticate(user=replan_data["owner"])
    assert api_client.get("/api/v1/planning/replan/proposals").status_code == 403
    assert api_client.post("/api/v1/planning/replan/propose", {}, format="json").status_code == 403


@pytest.mark.django_db
def test_propose_is_dry_run_then_apply_preserves_queue_and_notifies(replan_data):
    outbox_before = Outbox.objects.count()
    proposal = replan.propose(
        disruption_type="RAIN",
        village_id=replan_data["village"].pk,
        window_start=replan_data["ws"],
        window_end=replan_data["we"],
        reason="Heavy rain in RainVille",
        actor=replan_data["owner"],
    )
    assert proposal.status == ReplanProposal.Status.PROPOSED
    assert proposal.summary["affected_count"] == 2
    assert proposal.summary["dry_run"] is True
    # Dry run must NOT touch existing assignments or outbox.
    replan_data["a1"].refresh_from_db()
    replan_data["a2"].refresh_from_db()
    assert replan_data["a1"].status == Assignment.Status.CONFIRMED
    assert replan_data["a2"].status == Assignment.Status.CONFIRMED
    assert Outbox.objects.count() == outbox_before

    applied = replan.apply(proposal.pk, actor=replan_data["owner"])
    assert applied.status == ReplanProposal.Status.APPLIED
    replan_data["a1"].refresh_from_db()
    replan_data["b1"].refresh_from_db()
    assert replan_data["a1"].status == Assignment.Status.CANCELLED
    assert replan_data["b1"].queue_ts == replan_data["q1"]
    assert Outbox.objects.filter(template_code="REPLAN_APPLIED").count() == 2

    # Replay must fail cleanly (never double-apply).
    with pytest.raises(BusinessRuleError, match="already APPLIED"):
        replan.apply(proposal.pk, actor=replan_data["owner"])


@pytest.mark.django_db
def test_stale_proposal_rolls_back_atomically(replan_data):
    proposal = replan.propose(
        disruption_type="RAIN",
        village_id=replan_data["village"].pk,
        window_start=replan_data["ws"],
        window_end=replan_data["we"],
        reason="Storm warning",
        actor=replan_data["owner"],
    )
    # Tamper with second assignment after proposal.
    Assignment.objects.filter(pk=replan_data["a2"].pk).update(status=Assignment.Status.CANCELLED)

    with pytest.raises(BusinessRuleError, match="changed since proposal"):
        replan.apply(proposal.pk, actor=replan_data["owner"])

    # First assignment MUST still be CONFIRMED (full rollback!).
    replan_data["a1"].refresh_from_db()
    proposal.refresh_from_db()
    assert replan_data["a1"].status == Assignment.Status.CONFIRMED
    assert proposal.status == ReplanProposal.Status.PROPOSED
    assert Outbox.objects.filter(template_code="REPLAN_APPLIED").count() == 0
