"""Farmer services: unit conversion, farmer/field master, village bigha factor, groups.

Business rules live here; the DB CHECK/UNIQUE constraints are the final guard.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from apps.common.audit import audit
from apps.common.errors import NotFound, ValidationFailed
from apps.farmers import selectors
from apps.farmers.models import (
    Farmer,
    FarmerGroup,
    Field,
    FromUnit,
    GroupMember,
    UnitConversion,
    Village,
)
from apps.farmers.validators import (
    validate_area_acres,
    validate_farmer_name,
    validate_label,
    validate_phone_format,
    validate_positive_value,
)
from django.db import IntegrityError, transaction
from django.db.models import Q

FOUR_DP = Decimal("0.0001")


@dataclass(frozen=True)
class Conversion:
    value: Decimal
    unit: str
    factor: Decimal
    acres: Decimal
    source: str


def resolve_factor(unit: str, village: Village) -> tuple[Decimal, str]:
    """Resolve the acres-per-unit factor: village bigha override → district default.

    Returns (factor, source) where source is ``village_bigha``, ``district_bigha`` or
    ``district_unit``. Raises VALIDATION_ERROR on the ``unit`` field when not configured.
    """
    unit = (unit or "").upper()
    if unit not in FromUnit.values:
        raise ValidationFailed(
            fields={"unit": [f"Unit must be one of {', '.join(FromUnit.values)}."]}
        )
    if unit == FromUnit.BIGHA and village.bigha_acres is not None:
        return village.bigha_acres, "village_bigha"
    row = UnitConversion.objects.filter(district=village.district, from_unit=unit).first()
    if row is None:
        label = "bigha factor" if unit == FromUnit.BIGHA else f"{unit} factor"
        raise ValidationFailed(fields={"unit": [f"{label} not configured for {village.district}."]})
    source = "district_bigha" if unit == FromUnit.BIGHA else "district_unit"
    return row.acres_per_unit, source


def convert(value: Decimal, unit: str, village: Village) -> Conversion:
    """Convert an entered field size to acres with the resolved factor (audit trail)."""
    validate_positive_value(value)
    factor, source = resolve_factor(unit, village)
    acres = (Decimal(value) * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    validate_area_acres(acres, field="value")
    return Conversion(
        value=Decimal(value).quantize(FOUR_DP),
        unit=(unit or "").upper(),
        factor=factor,
        acres=acres,
        source=source,
    )


def to_acres(value: Decimal, unit: str, village: Village) -> Decimal:
    """Public helper: entered value + unit + village → acres rounded to 2 dp."""
    return convert(Decimal(str(value)), unit, village).acres


def get_village(village_id) -> Village:
    village = selectors.get_village(village_id)
    if village is None:
        raise NotFound("Village not found.")
    return village


@transaction.atomic
def create_farmer(
    *, name: str, phone: str, village: Village | int, language: str = "hi", actor=None
) -> Farmer:
    validate_phone_format(phone)
    cleaned = validate_farmer_name(name)
    village_obj = village if isinstance(village, Village) else get_village(village)
    if selectors.farmer_by_phone(phone) is not None:
        raise ValidationFailed(fields={"phone": ["A farmer with this phone already exists."]})
    try:
        with transaction.atomic():
            farmer = Farmer.objects.create(
                name=cleaned, phone=phone, village=village_obj, language=language or "hi"
            )
    except IntegrityError as exc:
        raise ValidationFailed(
            fields={"phone": ["A farmer with this phone already exists."]}
        ) from exc
    audit(actor, "farmer", farmer.pk, "CREATE", after={"phone": farmer.phone, "name": farmer.name})
    return farmer


@transaction.atomic
def update_farmer(farmer: Farmer, *, actor=None, **changes) -> Farmer:
    before = {"name": farmer.name, "village_id": farmer.village_id, "language": farmer.language}
    if "name" in changes:
        farmer.name = validate_farmer_name(changes["name"])
    if "village" in changes and changes["village"] is not None:
        village = changes["village"]
        farmer.village = village if isinstance(village, Village) else get_village(village)
    if "language" in changes and changes["language"]:
        farmer.language = changes["language"]
    farmer.save()
    audit(
        actor,
        "farmer",
        farmer.pk,
        "UPDATE",
        before=before,
        after={"name": farmer.name, "village_id": farmer.village_id, "language": farmer.language},
    )
    return farmer


@transaction.atomic
def create_field(
    *,
    farmer: Farmer,
    label: str,
    value: Decimal,
    unit: str,
    village: Village | int | None = None,
    lat: float | None = None,
    lng: float | None = None,
    actor=None,
) -> Field:
    """Create a field: convert to acres once and keep the entered value/unit/factor for audit."""
    clean_label = validate_label(label)
    village_obj = (
        village
        if isinstance(village, Village)
        else get_village(village)
        if village is not None
        else farmer.village
    )
    conv = convert(Decimal(str(value)), unit, village_obj)
    if Field.objects.filter(farmer=farmer, label=clean_label).exists():
        raise ValidationFailed(
            fields={"label": ["This farmer already has a field with that label."]}
        )
    try:
        with transaction.atomic():
            field = Field.objects.create(
                farmer=farmer,
                village=village_obj,
                label=clean_label,
                area_acres=conv.acres,
                entered_value=conv.value,
                entered_unit=conv.unit,
                factor_used=conv.factor,
                lat=lat,
                lng=lng,
            )
    except IntegrityError as exc:
        raise ValidationFailed(
            fields={"label": ["This farmer already has a field with that label."]}
        ) from exc
    audit(actor, "field", field.pk, "CREATE", after={"area_acres": str(field.area_acres)})
    return field


@transaction.atomic
def update_village_bigha(village: Village, *, bigha_acres: Decimal | None, actor=None) -> Village:
    """Set or clear the per-village bigha override (owner/manager only at the view)."""
    before = {"bigha_acres": str(village.bigha_acres) if village.bigha_acres is not None else None}
    if bigha_acres is not None and Decimal(bigha_acres) <= 0:
        raise ValidationFailed(fields={"bigha_acres": ["Must be greater than 0."]})
    village.bigha_acres = bigha_acres
    village.save(update_fields=["bigha_acres"])
    audit(
        actor,
        "village",
        village.pk,
        "UPDATE",
        before=before,
        after={"bigha_acres": str(village.bigha_acres) if village.bigha_acres else None},
        reason="bigha factor override",
    )
    return village


@transaction.atomic
def create_group(
    *, name: str, leader: Farmer | None = None, village=None, actor=None
) -> FarmerGroup:
    cleaned = (name or "").strip()
    if len(cleaned) < 2:
        raise ValidationFailed(fields={"name": ["Enter a group name."]})
    group = FarmerGroup.objects.create(name=cleaned, leader=leader, village=village)
    audit(actor, "farmer_group", group.pk, "CREATE", after={"name": group.name})
    return group


@transaction.atomic
def add_group_member(group: FarmerGroup, farmer: Farmer) -> GroupMember:
    member, created = GroupMember.objects.get_or_create(group=group, farmer=farmer)
    if not created:
        raise ValidationFailed(fields={"farmer": ["Farmer is already a member of this group."]})
    return member


def list_groups_with_counts():
    return selectors.list_groups()


__all__ = [
    "Conversion",
    "add_group_member",
    "convert",
    "create_farmer",
    "create_field",
    "create_group",
    "get_village",
    "list_groups_with_counts",
    "resolve_factor",
    "to_acres",
    "update_farmer",
    "update_village_bigha",
    "Q",
]
