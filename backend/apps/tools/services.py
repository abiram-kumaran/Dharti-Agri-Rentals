"""Small-tool checkout/return settlement (docs/04 §4.8, F13).

Money is Decimal everywhere; the deposit lifecycle is append-only ledger rows:
DEPOSIT_RECEIVED (+deposit), DEPOSIT_APPLIED (-applied), DEPOSIT_REFUNDED (-refund) net to
zero once the tool is returned. Rental and late fees stay as normal farmer dues.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import ROUND_CEILING, Decimal

from apps.accounts.selectors import get_setting
from apps.billing import services as billing_services
from apps.common.audit import audit
from apps.common.errors import BusinessRuleError, NotFound, ValidationFailed
from apps.common.money import quantize_money
from apps.farmers.models import Farmer
from apps.notifications.models import Outbox
from apps.notifications.services import enqueue
from apps.scheduling.allocator import ZONE
from apps.tools.models import Condition, ToolCheckout, ToolItem
from django.db import IntegrityError, transaction
from django.utils import timezone

DAY_SECONDS = Decimal(86400)
STAFF_ROLES = {"OWNER", "MANAGER"}


def _as_dt(value, field: str) -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        from django.utils.dateparse import parse_datetime

        dt = parse_datetime(str(value)) if value not in (None, "") else None
        if dt is None:
            raise ValidationFailed(fields={field: ["Enter a valid ISO-8601 datetime."]})
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def ceil_days(delta: timedelta) -> int:
    if delta.total_seconds() <= 0:
        return 0
    seconds = Decimal(str(delta.total_seconds()))
    return int((seconds / DAY_SECONDS).to_integral_value(rounding=ROUND_CEILING))


def days_late_between(due_at: datetime, at: datetime) -> int:
    return max(0, ceil_days(at - due_at))


def rental_days_between(out_at: datetime, due_at: datetime) -> int:
    return max(1, ceil_days(due_at - out_at))


def settlement_for(checkout: ToolCheckout) -> dict:
    deposit = quantize_money(checkout.deposit_held)
    damage = quantize_money(checkout.damage_charge or Decimal("0.00"))
    applied = min(deposit, damage)
    refund = quantize_money(deposit - applied)
    shortfall = quantize_money(max(Decimal("0.00"), damage - deposit))
    return {
        "deposit_held": str(deposit),
        "damage_charge": str(damage),
        "applied": str(quantize_money(applied)),
        "refund": str(refund),
        "shortfall": str(shortfall),
    }


def _staff_override(actor, override_reason: str | None) -> str | None:
    reason = (override_reason or "").strip()
    if not reason:
        return None
    if getattr(actor, "role", None) not in STAFF_ROLES:
        raise ValidationFailed(
            fields={"override_reason": ["Only OWNER or MANAGER can override checkout blocks."]}
        )
    if len(reason) < 10:
        raise ValidationFailed(
            fields={"override_reason": ["Override reason must be at least 10 characters."]}
        )
    return reason


@transaction.atomic
def checkout_tool(
    *,
    tool,
    farmer,
    due_at,
    out_at=None,
    out_condition=Condition.GOOD,
    condition_notes: str = "",
    override_reason: str | None = None,
    actor=None,
) -> ToolCheckout:
    """Check out one IN_STORE tool after lock, overdue/dues checks and deposit ledger row."""
    if actor is None:
        raise ValidationFailed(fields={"actor": ["An authenticated staff user is required."]})
    tool_pk = tool.pk if isinstance(tool, ToolItem) else tool
    tool_obj = ToolItem.objects.select_for_update().filter(pk=tool_pk).first()
    if tool_obj is None:
        raise NotFound("Tool not found.")
    farmer_obj = farmer if isinstance(farmer, Farmer) else Farmer.objects.filter(pk=farmer).first()
    if farmer_obj is None:
        raise NotFound("Farmer not found.")

    now = _as_dt(out_at or timezone.now(), "out_at")
    due = _as_dt(due_at, "due_at")
    if due <= now:
        raise ValidationFailed(fields={"due_at": ["Due time must be after checkout time."]})
    if out_condition not in Condition.values:
        raise ValidationFailed(fields={"out_condition": ["Invalid tool condition."]})

    if tool_obj.status == ToolItem.Status.CHECKED_OUT:
        raise BusinessRuleError(
            "TOOL_ALREADY_OUT", f"{tool_obj.asset_code} is already checked out."
        )
    if tool_obj.status != ToolItem.Status.IN_STORE:
        raise BusinessRuleError(
            "TOOL_UNAVAILABLE",
            f"{tool_obj.asset_code} is {tool_obj.status} and cannot be checked out.",
        )
    if ToolCheckout.objects.filter(tool=tool_obj, in_at__isnull=True).exists():
        raise BusinessRuleError("TOOL_ALREADY_OUT")

    override = _staff_override(actor, override_reason)
    overdue = ToolCheckout.objects.filter(
        farmer=farmer_obj, in_at__isnull=True, due_at__lt=now
    ).exists()
    max_unpaid = quantize_money(get_setting("TOOL_MAX_UNPAID"))
    dues = billing_services.farmer_dues_balance(farmer_obj)
    violations: list[str] = []
    if overdue:
        violations.append("OVERDUE_TOOL")
    if dues > max_unpaid:
        violations.append("UNPAID_DUES")
    if violations and override is None:
        if overdue:
            raise BusinessRuleError(
                "TOOL_OVERDUE_PENDING",
                "This farmer has an overdue tool; collect it before a new checkout.",
            )
        raise BusinessRuleError(
            "TOOL_DUES_LIMIT",
            f"Unpaid dues ₹{dues} exceed the ₹{max_unpaid} checkout limit.",
        )

    deposit = quantize_money(get_setting("TOOL_DEPOSIT"))
    try:
        with transaction.atomic():
            checkout = ToolCheckout.objects.create(
                tool=tool_obj,
                farmer=farmer_obj,
                out_at=now,
                due_at=due,
                out_condition=out_condition,
                condition_notes=(condition_notes or "").strip(),
                deposit_held=deposit,
                checked_out_by=actor,
            )
    except IntegrityError as exc:
        raise BusinessRuleError("TOOL_ALREADY_OUT") from exc

    billing_services.record_deposit_received(checkout, actor=actor)
    tool_obj.status = ToolItem.Status.CHECKED_OUT
    tool_obj.save(update_fields=["status"])
    audit(
        actor,
        "tool_checkout",
        checkout.pk,
        "CHECKOUT",
        after={
            "tool": tool_obj.asset_code,
            "farmer": farmer_obj.pk,
            "out_at": now.isoformat(),
            "due_at": due.isoformat(),
            "out_condition": out_condition,
            "deposit_held": str(deposit),
        },
    )
    if violations:
        audit(
            actor,
            "tool_checkout",
            checkout.pk,
            "OVERRIDE",
            before={"violations": violations, "dues": str(dues)},
            after={"tool": tool_obj.asset_code, "farmer": farmer_obj.pk},
            reason=override,
        )
    return checkout


@transaction.atomic
def return_tool(
    *,
    checkout,
    in_condition,
    in_at=None,
    condition_notes: str = "",
    damage_charge=None,
    actor=None,
) -> ToolCheckout:
    """Settle a return: rental + late + damage invoice, deposit applied/refunded, tool status."""
    if actor is None:
        raise ValidationFailed(fields={"actor": ["An authenticated staff user is required."]})
    checkout_pk = checkout.pk if isinstance(checkout, ToolCheckout) else checkout
    checkout_obj = ToolCheckout.objects.select_for_update().filter(pk=checkout_pk).first()
    if checkout_obj is None:
        raise NotFound("Tool checkout not found.")
    if checkout_obj.in_at is not None:
        return checkout_obj  # idempotent replay
    if in_condition not in Condition.values:
        raise ValidationFailed(fields={"in_condition": ["Invalid tool condition."]})

    returned_at = _as_dt(in_at or timezone.now(), "in_at")
    if returned_at < checkout_obj.out_at:
        raise ValidationFailed(fields={"in_at": ["Return time cannot be before checkout."]})
    tool = ToolItem.objects.select_for_update().filter(pk=checkout_obj.tool_id).first()
    if tool is None:
        raise NotFound("Tool not found.")

    days_late = days_late_between(checkout_obj.due_at, returned_at)
    rental_days = rental_days_between(checkout_obj.out_at, checkout_obj.due_at)
    late_rate = quantize_money(get_setting("TOOL_LATE_FEE_PER_DAY"))
    late_fee = quantize_money(Decimal(days_late) * late_rate)

    if in_condition in (Condition.GOOD, Condition.MINOR_WEAR):
        damage = quantize_money(0)
    elif in_condition == Condition.LOST:
        replacement = tool.replacement_value
        if replacement is None:
            replacement = get_setting("TOOL_REPLACEMENT_VALUE")
        damage = quantize_money(replacement)
    else:  # DAMAGED
        if damage_charge is None:
            raise ValidationFailed(
                fields={"damage_charge": ["Enter a damage charge for a damaged tool."]}
            )
        damage = quantize_money(damage_charge)
        if damage < 0:
            raise ValidationFailed(fields={"damage_charge": ["Cannot be negative."]})

    invoice = billing_services.create_invoice_for_checkout(
        checkout_obj,
        rental_days=rental_days,
        days_late=days_late,
        late_fee=late_fee,
        damage_charge=damage,
        actor=actor,
    )
    settlement = billing_services.apply_deposit_to_invoice(
        invoice, checkout_obj, damage_charge=damage, actor=actor
    )

    refund_amount = quantize_money(settlement["refund"])
    checkout_obj.in_at = returned_at
    checkout_obj.in_condition = in_condition
    checkout_obj.condition_notes = (condition_notes or "").strip()
    checkout_obj.days_late = days_late
    checkout_obj.late_fee = late_fee
    checkout_obj.damage_charge = damage
    checkout_obj.refund_amount = refund_amount
    checkout_obj.checked_in_by = actor
    checkout_obj.save(
        update_fields=[
            "in_at",
            "in_condition",
            "condition_notes",
            "days_late",
            "late_fee",
            "damage_charge",
            "refund_amount",
            "checked_in_by",
        ]
    )

    if in_condition == Condition.LOST:
        tool.status = ToolItem.Status.RETIRED
    elif in_condition == Condition.DAMAGED:
        tool.status = ToolItem.Status.UNDER_REPAIR
    else:
        tool.status = ToolItem.Status.IN_STORE
    tool.save(update_fields=["status"])
    audit(
        actor,
        "tool_checkout",
        checkout_obj.pk,
        "RETURN",
        after={
            "tool": tool.asset_code,
            "returned_at": returned_at.isoformat(),
            "in_condition": in_condition,
            "days_late": days_late,
            "late_fee": str(late_fee),
            "damage_charge": str(damage),
            "applied": str(settlement["applied"]),
            "refund": str(refund_amount),
            "invoice": invoice.invoice_no,
            "invoice_total": str(invoice.total),
        },
    )
    return checkout_obj


def send_overdue_reminders(*, now: datetime | None = None) -> int:
    """Queue one Hindi ``TOOL_OVERDUE`` outbox row per overdue checkout per IST day.

    Returns the number of newly queued messages (replays/dedupe keys return existing rows).
    """
    moment = now or timezone.now()
    day_key = moment.astimezone(ZONE).date().isoformat()
    late_rate = str(quantize_money(get_setting("TOOL_LATE_FEE_PER_DAY")))
    created = 0
    qs = (
        ToolCheckout.objects.filter(in_at__isnull=True, due_at__lt=moment)
        .select_related("tool", "farmer")
        .order_by("due_at", "id")
    )
    for checkout in qs:
        dedupe_key = f"tool-overdue:{checkout.pk}:{day_key}"
        if Outbox.objects.filter(dedupe_key=dedupe_key).exists():
            continue
        tool = checkout.tool
        enqueue(
            "TOOL_OVERDUE",
            farmer=checkout.farmer,
            payload={
                "farmer_name": checkout.farmer.name,
                "tool_name": f"{tool.get_tool_type_display()} ({tool.asset_code})",
                "due_date": checkout.due_at.astimezone(ZONE).strftime("%d-%m-%Y"),
                "late_fee": late_rate,
            },
            dedupe_key=dedupe_key,
            phone=checkout.farmer.phone,
        )
        created += 1
    return created


__all__ = [
    "checkout_tool",
    "days_late_between",
    "rental_days_between",
    "return_tool",
    "send_overdue_reminders",
    "settlement_for",
]
