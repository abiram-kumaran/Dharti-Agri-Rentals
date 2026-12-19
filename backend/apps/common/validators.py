"""Shared validators used by models, serializers and services."""

from __future__ import annotations

import re

from django.core.exceptions import ValidationError

PHONE_RE = re.compile(r"^[6-9][0-9]{9}$")
NAME_MIN = 2
NAME_MAX = 80
REASON_MIN = 10


def validate_phone(value: str) -> None:
    if not PHONE_RE.match(value or ""):
        raise ValidationError("Enter a valid 10-digit mobile number.")


def validate_name(value: str) -> None:
    cleaned = (value or "").strip()
    if not (NAME_MIN <= len(cleaned) <= NAME_MAX):
        raise ValidationError(f"Name must be {NAME_MIN}-{NAME_MAX} characters.")


def validate_reason(value: str) -> None:
    if len((value or "").strip()) < REASON_MIN:
        raise ValidationError(f"Reason must be at least {REASON_MIN} characters.")
