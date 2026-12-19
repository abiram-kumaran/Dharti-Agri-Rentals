"""Field operations: Job proof, idle events, fuel logs (docs/03, docs/04 §4.6)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Job(models.Model):
    class Status(models.TextChoices):
        STARTED = "STARTED", "Started"
        AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION", "Awaiting confirmation"
        CONFIRMED = "CONFIRMED", "Confirmed"
        DISPUTED = "DISPUTED", "Disputed"
        BILLED = "BILLED", "Billed"
        CANCELLED = "CANCELLED", "Cancelled"

    class AreaMethod(models.TextChoices):
        OPERATOR_ESTIMATE = "OPERATOR_ESTIMATE", "Operator estimate"
        GPS_WALK = "GPS_WALK", "GPS walk"
        FARMER_CLAIM = "FARMER_CLAIM", "Farmer claim"

    class ConfirmMethod(models.TextChoices):
        ON_SCREEN = "ON_SCREEN", "On-screen tap"
        OTP = "OTP", "OTP"
        STAFF_OVERRIDE = "STAFF_OVERRIDE", "Staff override"

    assignment = models.OneToOneField(
        "scheduling.Assignment", on_delete=models.PROTECT, related_name="job"
    )
    client_uuid = models.UUIDField(unique=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.STARTED)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    start_hour_meter = models.DecimalField(max_digits=10, decimal_places=2)
    end_hour_meter = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    claimed_area_acres = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    recorded_area_acres = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    area_method = models.CharField(max_length=20, choices=AreaMethod.choices, null=True, blank=True)
    start_lat = models.FloatField(null=True, blank=True)
    start_lng = models.FloatField(null=True, blank=True)
    end_lat = models.FloatField(null=True, blank=True)
    end_lng = models.FloatField(null=True, blank=True)
    start_meter_photo = models.FileField(upload_to="jobs/", null=True, blank=True)
    finish_photo = models.FileField(upload_to="jobs/", null=True, blank=True)
    confirmed_by_farmer_at = models.DateTimeField(null=True, blank=True)
    confirm_method = models.CharField(
        max_length=16, choices=ConfirmMethod.choices, null=True, blank=True
    )
    otp_hash = models.CharField(max_length=128, blank=True, default="")
    otp_expires_at = models.DateTimeField(null=True, blank=True)
    discrepancy_flag = models.BooleanField(default=False)
    meter_gap_flag = models.BooleanField(default=False)
    dispute_note = models.TextField(blank=True, default="")
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="resolved_jobs",
    )
    resolution_note = models.TextField(blank=True, default="")
    final_area_acres = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Additive F1 Area Ledger fields (PE Phase 5; nullable/defaulted for old clients).
    claimed_area_value = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    claimed_unit = models.CharField(max_length=10, null=True, blank=True)
    measured_area_acres = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    area_source = models.CharField(max_length=16, null=True, blank=True)
    tolerance_pct = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    billed_area_acres = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    area_dispute = models.BooleanField(default=False)
    gps_track_summary = models.JSONField(null=True, blank=True)
    payload_version = models.PositiveSmallIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "operations_job"
        constraints = [
            models.CheckConstraint(
                condition=Q(end_hour_meter__isnull=True)
                | Q(end_hour_meter__gte=F("start_hour_meter")),
                name="job_end_meter_gte_start",
            ),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True) | Q(ended_at__gte=F("started_at")),
                name="job_ended_at_gte_started_at",
            ),
            models.CheckConstraint(
                condition=Q(recorded_area_acres__isnull=True) | Q(recorded_area_acres__gt=0),
                name="job_recorded_area_positive",
            ),
            models.CheckConstraint(
                condition=Q(final_area_acres__isnull=True) | Q(final_area_acres__gt=0),
                name="job_final_area_positive",
            ),
        ]
        indexes = [models.Index(fields=["status"], name="job_status_idx")]

    def __str__(self) -> str:
        return f"Job {self.pk} ({self.status})"


class IdleEvent(models.Model):
    class Reason(models.TextChoices):
        STUCK_IN_SOIL = "STUCK_IN_SOIL", "Stuck in soil"
        WEATHER = "WEATHER", "Weather"
        BREAKDOWN = "BREAKDOWN", "Breakdown"
        FARMER_DELAY = "FARMER_DELAY", "Farmer delay"
        OTHER = "OTHER", "Other"

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="idle_events")
    client_uuid = models.UUIDField(unique=True)
    minutes = models.PositiveIntegerField()
    reason = models.CharField(max_length=16, choices=Reason.choices)
    billable = models.BooleanField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="decided_idle_events",
    )
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "operations_idleevent"
        constraints = [
            models.CheckConstraint(condition=Q(minutes__gt=0), name="idle_minutes_gt_0"),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class FuelLog(models.Model):
    machine = models.ForeignKey(
        "catalog.Machine", on_delete=models.PROTECT, related_name="fuel_logs"
    )
    job = models.ForeignKey(
        Job, null=True, blank=True, on_delete=models.SET_NULL, related_name="fuel_logs"
    )
    client_uuid = models.UUIDField(null=True, blank=True, unique=True)
    litres = models.DecimalField(max_digits=8, decimal_places=2)
    cost = models.DecimalField(max_digits=12, decimal_places=2)
    hour_meter_at_fill = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    filled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="fuel_logs"
    )
    filled_at = models.DateTimeField()

    class Meta:
        db_table = "operations_fuellog"
        constraints = [
            models.CheckConstraint(condition=Q(litres__gt=0), name="fuellog_litres_gt_0"),
            models.CheckConstraint(condition=Q(cost__gte=0), name="fuellog_cost_gte_0"),
            models.CheckConstraint(
                condition=Q(hour_meter_at_fill__isnull=True) | Q(hour_meter_at_fill__gte=0),
                name="fuellog_meter_gte_0",
            ),
        ]
        indexes = [models.Index(fields=["machine", "filled_at"], name="fuellog_machine_time_idx")]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"
