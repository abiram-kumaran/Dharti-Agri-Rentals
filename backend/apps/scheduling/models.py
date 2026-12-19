"""Scheduling: intake, bookings, fair queue, priority overrides, assignments.

The database itself refuses overlapping active assignments via PostgreSQL GiST
EXCLUDE constraints on machine, implement and operator (docs/03, docs/04 §4.2).
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models
from django.db.models import F, Q, Value
from django.utils import timezone


class Booking(models.Model):
    class Crop(models.TextChoices):
        SOYBEAN = "SOYBEAN", "Soybean"
        WHEAT = "WHEAT", "Wheat"
        OTHER = "OTHER", "Other"

    class Source(models.TextChoices):
        CALL = "CALL", "Phone call"
        MISSED_CALL = "MISSED_CALL", "Missed call"
        WHATSAPP_VOICE = "WHATSAPP_VOICE", "WhatsApp voice note"
        WALK_IN = "WALK_IN", "Walk-in"
        APP = "APP", "App (system suggested)"

    class Status(models.TextChoices):
        REQUESTED = "REQUESTED", "Requested"
        WAITLISTED = "WAITLISTED", "Waitlisted"
        CONFIRMED = "CONFIRMED", "Confirmed"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        NO_SHOW = "NO_SHOW", "No show"

    # token_no is the public queue token and the primary key (bigint IDENTITY).
    token_no = models.BigAutoField(primary_key=True)
    farmer = models.ForeignKey("farmers.Farmer", on_delete=models.PROTECT, related_name="bookings")
    field = models.ForeignKey("farmers.Field", on_delete=models.PROTECT, related_name="bookings")
    service_type = models.ForeignKey(
        "catalog.ServiceType", on_delete=models.PROTECT, related_name="bookings"
    )
    group = models.ForeignKey(
        "farmers.FarmerGroup",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bookings",
    )
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children"
    )
    crop = models.CharField(max_length=10, choices=Crop.choices, null=True, blank=True)
    window_start = models.DateTimeField()
    window_end = models.DateTimeField()
    est_acres = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    est_hours = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.CALL)
    priority_tier = models.SmallIntegerField(default=2)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REQUESTED)
    queue_ts = models.DateTimeField(default=timezone.now)
    # Allocator ETA for WAITLISTED bookings (docs/04 §4.3); null = "unknown".
    estimated_start = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_bookings",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "scheduling_booking"
        constraints = [
            models.CheckConstraint(
                condition=Q(window_end__gt=F("window_start")), name="booking_window_valid"
            ),
            models.CheckConstraint(
                condition=Q(priority_tier__gte=1) & Q(priority_tier__lte=3),
                name="booking_priority_tier_range",
            ),
            models.CheckConstraint(
                condition=Q(est_acres__isnull=True) | Q(est_acres__gt=0),
                name="booking_est_acres_positive",
            ),
            models.CheckConstraint(
                condition=Q(est_hours__isnull=True) | Q(est_hours__gt=0),
                name="booking_est_hours_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=["service_type", "status", "priority_tier", "queue_ts"],
                name="booking_queue_idx",
            ),
            models.Index(fields=["farmer", "-created_at"], name="booking_farmer_recent_idx"),
        ]

    def __str__(self) -> str:
        return f"#{self.token_no} {self.status}"


class IntakeRequest(models.Model):
    """First capture point for any call/missed call/voice/walk-in (F01). Row is saved before
    anything else can fail; unknown phone numbers are allowed."""

    class Channel(models.TextChoices):
        CALL = "CALL", "Phone call"
        MISSED_CALL = "MISSED_CALL", "Missed call"
        WHATSAPP_VOICE = "WHATSAPP_VOICE", "WhatsApp voice note"
        WALK_IN = "WALK_IN", "Walk-in"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        CONVERTED = "CONVERTED", "Converted"
        CLOSED = "CLOSED", "Closed"

    channel = models.CharField(max_length=16, choices=Channel.choices)
    phone = models.CharField(max_length=10)
    note = models.TextField(blank=True, default="")
    audio_ref = models.FileField(upload_to="voice_notes/", null=True, blank=True)
    received_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    booking = models.ForeignKey(
        Booking, null=True, blank=True, on_delete=models.SET_NULL, related_name="intake_requests"
    )
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="handled_intake",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "scheduling_intakerequest"
        constraints = [
            models.CheckConstraint(
                condition=Q(phone__regex=r"^[0-9]{10}$"), name="intake_phone_10_digits"
            ),
        ]
        indexes = [models.Index(fields=["status", "-received_at"], name="intake_status_recent_idx")]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class PriorityOverride(models.Model):
    booking = models.ForeignKey(
        Booking, on_delete=models.CASCADE, related_name="priority_overrides"
    )
    from_tier = models.SmallIntegerField()
    to_tier = models.SmallIntegerField()
    reason = models.TextField()
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="priority_overrides"
    )
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "scheduling_priorityoverride"
        constraints = [
            models.CheckConstraint(
                condition=Q(reason__regex=r"^(.|\n){10,}$") & ~Q(reason__regex=r"^\s*$"),
                name="priority_override_reason_min10",
            ),
            models.CheckConstraint(
                condition=Q(from_tier__gte=1) & Q(from_tier__lte=3),
                name="priority_override_from_tier_range",
            ),
            models.CheckConstraint(
                condition=Q(to_tier__gte=1) & Q(to_tier__lte=3),
                name="priority_override_to_tier_range",
            ),
            models.CheckConstraint(
                condition=~Q(from_tier=F("to_tier")), name="priority_override_tier_changes"
            ),
        ]
        indexes = [models.Index(fields=["-at"], name="priority_override_recent_idx")]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class Assignment(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Confirmed"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        DONE = "DONE", "Done"
        CANCELLED = "CANCELLED", "Cancelled"
        # Reserved (D11); unused in P0 but part of the active set in the exclusion constraint.
        HELD = "HELD", "Held (reserved)"
        EXPIRED = "EXPIRED", "Expired (reserved)"

    ACTIVE_STATUSES = ["HELD", "CONFIRMED", "IN_PROGRESS"]

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="assignments")
    machine = models.ForeignKey(
        "catalog.Machine",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    implement = models.ForeignKey(
        "catalog.Machine",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="implement_assignments",
    )
    operator = models.ForeignKey(
        "catalog.Operator",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    # work_period is the actual job window; blocked_period = work_period padded by buffer.
    work_period = DateTimeRangeField()
    blocked_period = DateTimeRangeField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CONFIRMED)
    cancel_reason = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_assignments",
    )

    class Meta:
        db_table = "scheduling_assignment"
        constraints = [
            models.CheckConstraint(
                condition=Q(blocked_period__contains=F("work_period")),
                name="assignment_blocked_contains_work",
            ),
            # machine_id IS DISTINCT FROM implement_id (also rejects both NULL).
            models.CheckConstraint(
                condition=(Q(machine__isnull=True) & Q(implement__isnull=False))
                | (Q(machine__isnull=False) & Q(implement__isnull=True))
                | (
                    Q(machine__isnull=False)
                    & Q(implement__isnull=False)
                    & ~Q(machine=F("implement"))
                ),
                name="assignment_machine_distinct_from_implement",
            ),
            ExclusionConstraint(
                name="no_machine_overlap",
                expressions=[
                    ("machine", RangeOperators.EQUAL),
                    ("blocked_period", RangeOperators.OVERLAPS),
                ],
                condition=Q(status__in=["HELD", "CONFIRMED", "IN_PROGRESS"], machine__isnull=False),
            ),
            ExclusionConstraint(
                name="no_implement_overlap",
                expressions=[
                    ("implement", RangeOperators.EQUAL),
                    ("blocked_period", RangeOperators.OVERLAPS),
                ],
                condition=Q(
                    status__in=["HELD", "CONFIRMED", "IN_PROGRESS"], implement__isnull=False
                ),
            ),
            ExclusionConstraint(
                name="no_operator_overlap",
                expressions=[
                    ("operator", RangeOperators.EQUAL),
                    ("blocked_period", RangeOperators.OVERLAPS),
                ],
                condition=Q(
                    status__in=["HELD", "CONFIRMED", "IN_PROGRESS"], operator__isnull=False
                ),
            ),
        ]
        indexes = [
            models.Index(fields=["booking"], name="assignment_booking_idx"),
            models.Index(fields=["status"], name="assignment_status_idx"),
        ]
        ordering = ["work_period"]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class QueueOverride(models.Model):
    """Additive F2 Fairness Ledger row capturing position before/after an override."""

    booking = models.ForeignKey(
        Booking, on_delete=models.CASCADE, related_name="fairness_overrides"
    )
    previous_position = models.PositiveIntegerField()
    new_position = models.PositiveIntegerField()
    reason = models.TextField()
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="fairness_queue_overrides",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "scheduling_queueoverride"
        constraints = [
            models.CheckConstraint(
                condition=Q(reason__regex=r"^(.|\n){1,}$") & ~Q(reason__regex=r"^\s*$"),
                name="queue_override_reason_non_empty",
            ),
        ]
        indexes = [models.Index(fields=["-created_at"], name="queue_override_recent_idx")]

    def __str__(self) -> str:
        return f"QueueOverride#{self.booking_id} {self.previous_position}->{self.new_position}"


__all__ = ["Assignment", "Booking", "IntakeRequest", "PriorityOverride", "QueueOverride", "Value"]
