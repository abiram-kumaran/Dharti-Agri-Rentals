"""Validation rules for farmers & fields (docs/05 Validation rules)."""

from __future__ import annotations

from decimal import Decimal

from apps.common.errors import ValidationFailed
from apps.common.validators import NAME_MAX, NAME_MIN, PHONE_RE

AREA_MAX_ACRES = Decimal("500")


def validate_phone_format(phone: str) -> None:
    if not PHONE_RE.match(phone or ""):
        raise ValidationFailed(fields={"phone": ["Enter a valid 10-digit mobile number."]})


def validate_farmer_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not (NAME_MIN <= len(cleaned) <= NAME_MAX):
        raise ValidationFailed(fields={"name": [f"Name must be {NAME_MIN}-{NAME_MAX} characters."]})
    return cleaned


def validate_positive_value(value: Decimal) -> None:
    if value is None or value <= 0:
        raise ValidationFailed(fields={"value": ["Enter a value greater than 0."]})


def validate_area_acres(area: Decimal, field: str = "area_acres") -> None:
    if area <= 0 or area > AREA_MAX_ACRES:
        raise ValidationFailed(
            fields={field: ["Area must be greater than 0 and at most 500 acres."]}
        )


def validate_label(label: str) -> str:
    cleaned = (label or "").strip()
    if not cleaned or len(cleaned) > 64:
        raise ValidationFailed(fields={"label": ["Enter a field label (1-64 characters)."]})
    return cleaned
