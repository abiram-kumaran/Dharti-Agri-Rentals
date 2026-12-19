"""Maintenance: service records, breakdowns, spare parts, subsidy & loan (docs/03)."""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q


class ServiceRecord(models.Model):
    class Kind(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Scheduled service"
        REPAIR = "REPAIR", "Repair"

    machine = models.ForeignKey(
        "catalog.Machine", on_delete=models.PROTECT, related_name="service_records"
    )
    kind = models.CharField(max_length=12, choices=Kind.choices)
    done_at_hours = models.DecimalField(max_digits=10, decimal_places=2)
    done_on = models.DateField()
    cost = models.DecimalField(max_digits=12, decimal_places=2)
    notes = models.TextField(blank=True, default="")
    mechanic = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="service_records",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "maintenance_servicerecord"
        constraints = [
            models.CheckConstraint(
                condition=Q(done_at_hours__gte=0), name="servicerecord_hours_gte_0"
            ),
            models.CheckConstraint(condition=Q(cost__gte=0), name="servicerecord_cost_gte_0"),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class Breakdown(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        MECHANIC_ASSIGNED = "MECHANIC_ASSIGNED", "Mechanic assigned"
        PART_WAITING = "PART_WAITING", "Waiting for part"
        RESOLVED = "RESOLVED", "Resolved"

    machine = models.ForeignKey(
        "catalog.Machine", on_delete=models.PROTECT, related_name="breakdowns"
    )
    job = models.ForeignKey(
        "operations.Job",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="breakdowns",
    )
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reported_breakdowns"
    )
    reported_at = models.DateTimeField()
    description = models.TextField()
    required_part = models.ForeignKey(
        "maintenance.SparePart",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="breakdowns",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "maintenance_breakdown"
        indexes = [
            models.Index(fields=["status", "-reported_at"], name="breakdown_status_recent_idx")
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class SparePart(models.Model):
    name = models.CharField(max_length=120)
    part_no = models.CharField(max_length=64, unique=True)
    qty_on_hand = models.IntegerField(default=0)
    reorder_level = models.IntegerField(default=0)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        db_table = "maintenance_sparepart"
        constraints = [
            models.CheckConstraint(condition=Q(qty_on_hand__gte=0), name="sparepart_qty_gte_0"),
            models.CheckConstraint(
                condition=Q(reorder_level__gte=0), name="sparepart_reorder_gte_0"
            ),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class PartUsage(models.Model):
    part = models.ForeignKey(SparePart, on_delete=models.PROTECT, related_name="usages")
    machine = models.ForeignKey(
        "catalog.Machine", on_delete=models.PROTECT, related_name="part_usages"
    )
    qty = models.PositiveIntegerField()
    breakdown = models.ForeignKey(
        Breakdown, null=True, blank=True, on_delete=models.SET_NULL, related_name="part_usages"
    )
    used_on = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "maintenance_partusage"
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0), name="partusage_qty_gt_0")]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class SubsidyClaim(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        FILED = "FILED", "Filed"
        APPROVED = "APPROVED", "Approved"
        RECEIVED = "RECEIVED", "Received"
        REJECTED = "REJECTED", "Rejected"

    machine = models.ForeignKey(
        "catalog.Machine", on_delete=models.PROTECT, related_name="subsidy_claims"
    )
    scheme = models.CharField(max_length=128)
    percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("40"))
    eligible_cost = models.DecimalField(max_digits=12, decimal_places=2)
    claim_amount = models.DecimalField(max_digits=12, decimal_places=2)
    cap_note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    filed_on = models.DateField(null=True, blank=True)
    received_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "maintenance_subsidyclaim"
        constraints = [
            models.CheckConstraint(
                condition=Q(eligible_cost__gte=0), name="subsidy_eligible_cost_gte_0"
            ),
            models.CheckConstraint(
                condition=Q(claim_amount__gte=0), name="subsidy_claim_amount_gte_0"
            ),
            models.CheckConstraint(
                condition=Q(percent__gte=0) & Q(percent__lte=100), name="subsidy_percent_range"
            ),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class Loan(models.Model):
    machine = models.ForeignKey("catalog.Machine", on_delete=models.PROTECT, related_name="loans")
    emi_amount = models.DecimalField(max_digits=12, decimal_places=2)
    due_day = models.PositiveSmallIntegerField()
    remaining_emis = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "maintenance_loan"
        constraints = [
            models.CheckConstraint(condition=Q(emi_amount__gte=0), name="loan_emi_gte_0"),
            models.CheckConstraint(
                condition=Q(due_day__gte=1) & Q(due_day__lte=28), name="loan_due_day_range"
            ),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class ChecklistRun(models.Model):
    machine = models.ForeignKey(
        "catalog.Machine", on_delete=models.PROTECT, related_name="checklist_runs"
    )
    run_date = models.DateField()
    items = models.JSONField(default=dict)
    done_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="checklist_runs"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "maintenance_checklistrun"
        constraints = [
            models.UniqueConstraint(
                fields=["machine", "run_date"], name="checklist_machine_date_unique"
            )
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"
