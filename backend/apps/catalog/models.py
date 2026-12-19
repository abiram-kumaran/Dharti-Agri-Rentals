"""Fleet catalog: service types, group rates, machines, operators, operator leave."""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models
from django.db.models import F, Q


class ServiceType(models.Model):
    class Code(models.TextChoices):
        TRACTOR_ROTAVATOR = "TRACTOR_ROTAVATOR", "Tractor + Rotavator"
        SEED_DRILL = "SEED_DRILL", "Seed Drill"
        COMBINE = "COMBINE", "Combine Harvester"
        STRAW_REAPER = "STRAW_REAPER", "Straw Reaper"
        SMALL_TOOL = "SMALL_TOOL", "Small Tool"

    class PricingUnit(models.TextChoices):
        HOUR = "HOUR", "Per hour"
        ACRE = "ACRE", "Per acre"
        DAY = "DAY", "Per day"

    class ImplementType(models.TextChoices):
        ROTAVATOR = "ROTAVATOR", "Rotavator"
        SEED_DRILL = "SEED_DRILL", "Seed Drill"
        REAPER = "REAPER", "Reaper"

    code = models.CharField(max_length=32, unique=True, choices=Code.choices)
    name = models.CharField(max_length=80)
    name_hi = models.CharField(max_length=80)
    pricing_unit = models.CharField(max_length=8, choices=PricingUnit.choices)
    base_rate = models.DecimalField(max_digits=12, decimal_places=2)
    needs_power_unit = models.BooleanField(default=True)
    implement_type = models.CharField(
        max_length=16, choices=ImplementType.choices, null=True, blank=True
    )
    needs_operator = models.BooleanField(default=True)
    est_acres_per_hour = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    is_agricultural = models.BooleanField(default=True)
    active = models.BooleanField(default=True)

    class Meta:
        db_table = "catalog_servicetype"
        constraints = [
            models.CheckConstraint(condition=Q(base_rate__gte=0), name="servicetype_rate_gte_0"),
            models.CheckConstraint(
                condition=Q(est_acres_per_hour__isnull=True) | Q(est_acres_per_hour__gt=0),
                name="servicetype_est_rate_positive",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class GroupRate(models.Model):
    group = models.ForeignKey("farmers.FarmerGroup", on_delete=models.CASCADE, related_name="rates")
    service_type = models.ForeignKey(
        ServiceType, on_delete=models.CASCADE, related_name="group_rates"
    )
    rate = models.DecimalField(max_digits=12, decimal_places=2)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "catalog_grouprate"
        constraints = [
            models.UniqueConstraint(
                fields=["group", "service_type", "valid_from"],
                name="grouprate_group_service_from_unique",
            ),
            models.CheckConstraint(condition=Q(rate__gte=0), name="grouprate_rate_gte_0"),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_to__gte=F("valid_from")),
                name="grouprate_validity_order",
            ),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class Machine(models.Model):
    class Kind(models.TextChoices):
        POWER_UNIT = "POWER_UNIT", "Power unit"
        IMPLEMENT = "IMPLEMENT", "Implement"
        SELF_PROPELLED = "SELF_PROPELLED", "Self-propelled"

    class MachineType(models.TextChoices):
        TRACTOR = "TRACTOR", "Tractor"
        ROTAVATOR = "ROTAVATOR", "Rotavator"
        SEED_DRILL = "SEED_DRILL", "Seed Drill"
        COMBINE = "COMBINE", "Combine"
        STRAW_REAPER = "STRAW_REAPER", "Straw Reaper"

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        OUT_OF_SERVICE = "OUT_OF_SERVICE", "Out of service"
        RETIRED = "RETIRED", "Retired"

    asset_code = models.CharField(max_length=16, unique=True)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    machine_type = models.CharField(max_length=16, choices=MachineType.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.AVAILABLE)
    engine_hours = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    service_interval_hours = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    last_service_hours = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    purchase_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    purchased_on = models.DateField(null=True, blank=True)
    home_village = models.ForeignKey(
        "farmers.Village", null=True, blank=True, on_delete=models.SET_NULL, related_name="machines"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "catalog_machine"
        constraints = [
            models.CheckConstraint(
                condition=Q(engine_hours__gte=0), name="machine_engine_hours_gte_0"
            ),
            models.CheckConstraint(
                condition=Q(last_service_hours__gte=0), name="machine_last_service_hours_gte_0"
            ),
            models.CheckConstraint(
                condition=Q(service_interval_hours__isnull=True) | Q(service_interval_hours__gt=0),
                name="machine_service_interval_positive",
            ),
        ]
        indexes = [models.Index(fields=["machine_type", "status"], name="machine_type_status_idx")]

    def __str__(self) -> str:
        return self.asset_code


class Operator(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="operator_profile",
    )
    name = models.CharField(max_length=80)
    hourly_wage = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    home_village = models.ForeignKey(
        "farmers.Village",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="operators",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "catalog_operator"
        constraints = [
            models.CheckConstraint(condition=Q(hourly_wage__gte=0), name="operator_wage_gte_0"),
        ]

    def __str__(self) -> str:
        return self.name


class OperatorUnavailability(models.Model):
    operator = models.ForeignKey(
        Operator, on_delete=models.CASCADE, related_name="unavailabilities"
    )
    period = DateTimeRangeField()
    reason = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "catalog_operatorunavailability"
        constraints = [
            ExclusionConstraint(
                name="no_operator_unavailability_overlap",
                expressions=[
                    ("operator", RangeOperators.EQUAL),
                    ("period", RangeOperators.OVERLAPS),
                ],
            ),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"
