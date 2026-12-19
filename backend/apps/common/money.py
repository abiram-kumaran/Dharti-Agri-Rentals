"""Money helpers. Never use float for money; always Decimal quantized to paise."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings

TWO_PLACES = Decimal("0.01")
ZERO = Decimal("0.00")


def to_decimal(value: object) -> Decimal:
    """Convert int/str/Decimal to Decimal without going through binary float."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        # str() avoids 0.1 -> 0.10000000000000000555
        return Decimal(str(value))
    return Decimal(value)  # type: ignore[arg-type]


def quantize_money(value: object) -> Decimal:
    """Round a money amount to 2 decimal places using ROUND_HALF_UP (docs/04 §4.7)."""
    return to_decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def format_money(value: object) -> str:
    """API convention: money is returned as a string like "1234.50"."""
    return str(quantize_money(value))


__all__ = ["ZERO", "TWO_PLACES", "format_money", "quantize_money", "to_decimal", "settings"]
