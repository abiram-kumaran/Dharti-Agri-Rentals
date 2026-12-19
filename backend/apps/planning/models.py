"""Additive planning models: OperationWindow (F3), Disruption & ReplanProposal (F5)."""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class OperationWindow(models.Model):
    """Crop-operation calendar window used by the F3 Season Capacity Planner.

    Seeded values are explicitly marked ``is_placeholder=True`` (see docs/12).
    """

    crop = models.CharField(max_length=24)
    operation = models.CharField(max_length=40)
    machine_type = models.CharField(max_length=16)
    start_week = models.PositiveSmallIntegerField(help_text="ISO week of year (1-53)")
    end_week = models.PositiveSmallIntegerField(help_text="ISO week of year (1-53)")
    hours_per_acre = models.DecimalField(max_digits=6, decimal_places=3, default=Decimal("1.000"))
    is_placeholder = models.BooleanField(default=True)
    notes = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "planning_operationwindow"
        constraints = [
            models.UniqueConstraint(
                fields=["crop", "operation", "machine_type"],
                name="operationwindow_crop_op_machine_unique",
            ),
            models.CheckConstraint(
                condition=Q(start_week__gte=1) & Q(start_week__lte=53),
                name="operationwindow_start_week_range",
            ),
            models.CheckConstraint(
                condition=Q(end_week__gte=1) & Q(end_week__lte=53),
                name="operationwindow_end_week_range",
            ),
            models.CheckConstraint(
                condition=Q(hours_per_acre__gt=0),
                name="operationwindow_hpa_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=["machine_type", "start_week", "end_week"], name="opwin_type_wk_idx"
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.crop} {self.operation} "
            f"({self.machine_type} W{self.start_week}-W{self.end_week})"
        )


class Disruption(models.Model):
    """Rain-out or breakdown event driving F5 dry-run re-plan proposals."""

    class Type(models.TextChoices):
        RAIN = "RAIN", "Rain-out"
        BREAKDOWN = "BREAKDOWN", "Breakdown"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        APPLIED = "APPLIED", "Applied"

    disruption_type = models.CharField(max_length=16, choices=Type.choices)
    village = models.ForeignKey(
        "farmers.Village",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="disruptions",
    )
    machine = models.ForeignKey(
        "catalog.Machine",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="disruptions",
    )
    window_start = models.DateTimeField()
    window_end = models.DateTimeField()
    reason = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_disruptions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "planning_disruption"
        constraints = [
            models.CheckConstraint(
                condition=Q(window_end__gt=F("window_start")),
                name="disruption_window_valid",
            ),
            models.CheckConstraint(
                condition=Q(village__isnull=False) | Q(machine__isnull=False),
                name="disruption_has_scope",
            ),
        ]
        indexes = [models.Index(fields=["-created_at"], name="disruption_recent_idx")]

    def __str__(self) -> str:
        return f"Disruption#{self.pk} {self.disruption_type} ({self.status})"


class ReplanProposal(models.Model):
    """Persisted dry-run diff for F5 re-plan. Nothing changes until apply() confirms it."""

    class Status(models.TextChoices):
        PROPOSED = "PROPOSED", "Proposed"
        APPLIED = "APPLIED", "Applied"
        SUPERSEDED = "SUPERSEDED", "Superseded"

    disruption = models.ForeignKey(Disruption, on_delete=models.CASCADE, related_name="proposals")
    diff = models.JSONField(default=list)
    summary = models.JSONField(default=dict)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROPOSED)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="replan_proposals",
    )
    applied_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="applied_replans",
    )
    applied_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "planning_replanproposal"
        indexes = [models.Index(fields=["status", "-created_at"], name="replan_status_idx")]

    def __str__(self) -> str:
        return f"ReplanProposal#{self.pk} ({self.status})"
