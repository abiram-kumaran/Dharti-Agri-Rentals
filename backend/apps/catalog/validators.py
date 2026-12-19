"""Validation helpers for catalog inputs."""

from __future__ import annotations

from decimal import Decimal

from apps.common.errors import ValidationFailed


def validate_non_negative(value, field: str) -> Decimal:
    if value is None or Decimal(str(value)) < 0:
        raise ValidationFailed(fields={field: ["Must be 0 or greater."]})
    return Decimal(str(value))


def validate_positive(value, field: str) -> Decimal:
    if value is None or Decimal(str(value)) <= 0:
        raise ValidationFailed(fields={field: ["Must be greater than 0."]})
    return Decimal(str(value))
