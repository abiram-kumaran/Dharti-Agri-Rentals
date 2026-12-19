"""Farmer master: villages, travel times, unit conversion, farmers, fields, groups, consent."""

from __future__ import annotations

from decimal import Decimal

from apps.common.validators import validate_phone
from django.conf import settings
from django.db import models


class Village(models.Model):
    name = models.CharField(max_length=80)
    district = models.CharField(max_length=80, default="Indore")
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    bigha_acres = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)

    class Meta:
        db_table = "farmers_village"
        constraints = [
            models.UniqueConstraint(
                fields=["name", "district"], name="village_name_district_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(bigha_acres__isnull=True) | models.Q(bigha_acres__gt=0),
                name="village_bigha_positive",
            ),
        ]
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.district})"


class TravelTime(models.Model):
    from_village = models.ForeignKey(Village, on_delete=models.CASCADE, related_name="travel_from")
    to_village = models.ForeignKey(Village, on_delete=models.CASCADE, related_name="travel_to")
    minutes = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "farmers_traveltime"
        constraints = [
            models.UniqueConstraint(
                fields=["from_village", "to_village"], name="travel_pair_unique"
            ),
            models.CheckConstraint(
                condition=~models.Q(from_village=models.F("to_village")), name="travel_from_ne_to"
            ),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class FromUnit(models.TextChoices):
    BIGHA = "BIGHA", "Bigha"
    ACRE = "ACRE", "Acre"
    HECTARE = "HECTARE", "Hectare"


class UnitConversion(models.Model):
    district = models.CharField(max_length=80)
    from_unit = models.CharField(max_length=10, choices=FromUnit.choices)
    acres_per_unit = models.DecimalField(max_digits=10, decimal_places=6)

    class Meta:
        db_table = "farmers_unitconversion"
        constraints = [
            models.UniqueConstraint(
                fields=["district", "from_unit"], name="unitconversion_district_unit_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(acres_per_unit__gt=0), name="unitconversion_factor_positive"
            ),
        ]

    def __str__(self) -> str:
        return f"1 {self.from_unit} = {self.acres_per_unit} ac ({self.district})"


class Farmer(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="farmer_profile",
    )
    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=10, unique=True, validators=[validate_phone])
    village = models.ForeignKey(Village, on_delete=models.PROTECT, related_name="farmers")
    language = models.CharField(max_length=8, default="hi")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "farmers_farmer"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(phone__regex=r"^[6-9][0-9]{9}$"), name="farmer_phone_format"
            ),
            models.CheckConstraint(
                condition=models.Q(name__regex=r"^(.|\n){2,80}$"),
                name="farmer_name_length",
            ),
        ]
        indexes = [models.Index(fields=["village"], name="farmer_village_idx")]

    def __str__(self) -> str:
        return f"{self.name} ({self.phone})"


class Field(models.Model):
    """Every field is stored once in acres (D7). entered_* + factor_used are audit only."""

    farmer = models.ForeignKey(Farmer, on_delete=models.CASCADE, related_name="fields")
    village = models.ForeignKey(Village, on_delete=models.PROTECT, related_name="fields")
    label = models.CharField(max_length=64)
    area_acres = models.DecimalField(max_digits=8, decimal_places=2)
    entered_value = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    entered_unit = models.CharField(max_length=10, null=True, blank=True)
    factor_used = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "farmers_field"
        constraints = [
            models.UniqueConstraint(fields=["farmer", "label"], name="field_farmer_label_unique"),
            models.CheckConstraint(
                condition=models.Q(area_acres__gt=0) & models.Q(area_acres__lte=Decimal("500")),
                name="field_area_range",
            ),
            models.CheckConstraint(
                condition=models.Q(entered_value__isnull=True) | models.Q(entered_value__gt=0),
                name="field_entered_value_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(factor_used__isnull=True) | models.Q(factor_used__gt=0),
                name="field_factor_used_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.farmer.name} / {self.label} ({self.area_acres} ac)"


class FarmerGroup(models.Model):
    name = models.CharField(max_length=80)
    leader = models.ForeignKey(
        Farmer, null=True, blank=True, on_delete=models.SET_NULL, related_name="led_groups"
    )
    village = models.ForeignKey(
        Village, null=True, blank=True, on_delete=models.SET_NULL, related_name="groups"
    )

    class Meta:
        db_table = "farmers_farmergroup"

    def __str__(self) -> str:
        return self.name


class GroupMember(models.Model):
    group = models.ForeignKey(FarmerGroup, on_delete=models.CASCADE, related_name="members")
    farmer = models.ForeignKey(Farmer, on_delete=models.CASCADE, related_name="group_memberships")

    class Meta:
        db_table = "farmers_groupmember"
        constraints = [
            models.UniqueConstraint(fields=["group", "farmer"], name="groupmember_unique"),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class ConsentMethod(models.TextChoices):
    VERBAL = "VERBAL", "Verbal"
    SCREEN = "SCREEN", "Screen"


class FarmerConsent(models.Model):
    farmer = models.ForeignKey(Farmer, on_delete=models.CASCADE, related_name="consents")
    purpose = models.CharField(max_length=120)
    text_version = models.CharField(max_length=32)
    method = models.CharField(max_length=10, choices=ConsentMethod.choices)
    given_at = models.DateTimeField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="recorded_consents",
    )

    class Meta:
        db_table = "farmers_farmerconsent"

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"
