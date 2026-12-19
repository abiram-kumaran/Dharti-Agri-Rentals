"""Small tools: sprayers/pumps, deposit-tracked checkouts (F13, docs/04 §4.8)."""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class ToolItem(models.Model):
    class ToolType(models.TextChoices):
        BATTERY_SPRAYER = "BATTERY_SPRAYER", "Battery sprayer"
        WATER_PUMP = "WATER_PUMP", "Water pump"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        IN_STORE = "IN_STORE", "In store"
        CHECKED_OUT = "CHECKED_OUT", "Checked out"
        UNDER_REPAIR = "UNDER_REPAIR", "Under repair"
        RETIRED = "RETIRED", "Retired"

    asset_code = models.CharField(max_length=16, unique=True)
    tool_type = models.CharField(max_length=16, choices=ToolType.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IN_STORE)
    deposit = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("1000"))
    replacement_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        db_table = "tools_toolitem"
        constraints = [
            models.CheckConstraint(condition=Q(deposit__gte=0), name="tool_deposit_gte_0"),
            models.CheckConstraint(
                condition=Q(replacement_value__isnull=True) | Q(replacement_value__gte=0),
                name="tool_replacement_gte_0",
            ),
        ]
        indexes = [models.Index(fields=["status", "tool_type"], name="tool_status_type_idx")]

    def __str__(self) -> str:
        return self.asset_code


class Condition(models.TextChoices):
    GOOD = "GOOD", "Good"
    MINOR_WEAR = "MINOR_WEAR", "Minor wear"
    DAMAGED = "DAMAGED", "Damaged"
    LOST = "LOST", "Lost"


class ToolCheckout(models.Model):
    tool = models.ForeignKey(ToolItem, on_delete=models.PROTECT, related_name="checkouts")
    farmer = models.ForeignKey(
        "farmers.Farmer", on_delete=models.PROTECT, related_name="tool_checkouts"
    )
    out_at = models.DateTimeField()
    due_at = models.DateTimeField()
    in_at = models.DateTimeField(null=True, blank=True)
    out_condition = models.CharField(max_length=12, choices=Condition.choices)
    in_condition = models.CharField(max_length=12, choices=Condition.choices, null=True, blank=True)
    condition_notes = models.TextField(blank=True, default="")
    deposit_held = models.DecimalField(max_digits=12, decimal_places=2)
    days_late = models.IntegerField(null=True, blank=True)
    late_fee = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    damage_charge = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    checked_out_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tool_checkouts_out"
    )
    checked_in_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tool_checkouts_in",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tools_toolcheckout"
        constraints = [
            models.CheckConstraint(
                condition=Q(due_at__gt=F("out_at")), name="toolcheckout_due_after_out"
            ),
            models.CheckConstraint(
                condition=Q(deposit_held__gte=0), name="toolcheckout_deposit_gte_0"
            ),
            models.CheckConstraint(
                condition=Q(in_at__isnull=True) | Q(in_at__gte=F("out_at")),
                name="toolcheckout_in_after_out",
            ),
            # A tool can have at most one open checkout (in_at IS NULL) — DB-enforced.
            models.UniqueConstraint(
                fields=["tool"], condition=Q(in_at__isnull=True), name="one_open_checkout_per_tool"
            ),
        ]
        indexes = [
            models.Index(
                fields=["due_at"], condition=Q(in_at__isnull=True), name="toolcheckout_open_due_idx"
            ),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"
