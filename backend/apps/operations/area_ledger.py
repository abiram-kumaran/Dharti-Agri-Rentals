"""F1 Claimed-vs-Measured Area Ledger helpers (PE Phase 5; active only when flag ON)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from apps.accounts.selectors import get_setting
from apps.farmers import services as farmer_services

VALID_AREA_SOURCES = {"manual", "gps", "estimate"}


def evaluate_area_reconciliation(
    *,
    village,
    claimed_area_value=None,
    claimed_unit: str | None = None,
    existing_claimed_acres=None,
    measured_area_acres=None,
    recorded_area_acres=None,
    area_source: str | None = None,
    tolerance_override=None,
) -> dict:
    """Compute claimed/measured/billed acres and dispute flag using village bigha + tolerance %.

    Pure calculation with edge-case safety:
    - Tolerance boundary is inclusive (|measured - claimed| / claimed * 100 <= tolerance → OK).
    - Missing or zero measured/claimed leaves dispute=False (no division by zero).
    """
    tol = (
        Decimal(str(tolerance_override))
        if tolerance_override is not None
        else Decimal(str(get_setting("GPS_TOLERANCE_PCT")))
    )
    tol = tol.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    claimed_acres = (
        Decimal(str(existing_claimed_acres)) if existing_claimed_acres is not None else None
    )
    c_val = None
    c_unit = None
    if claimed_area_value not in (None, "") and claimed_unit:
        c_val = Decimal(str(claimed_area_value))
        c_unit = str(claimed_unit).upper()
        claimed_acres = farmer_services.to_acres(c_val, c_unit, village)

    measured = (
        Decimal(str(measured_area_acres))
        if measured_area_acres not in (None, "")
        else (Decimal(str(recorded_area_acres)) if recorded_area_acres not in (None, "") else None)
    )
    if measured is not None:
        measured = measured.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    source = (area_source or "manual").strip().lower()
    if source not in VALID_AREA_SOURCES:
        source = "manual"

    diff_pct: Decimal | None = None
    dispute = False
    billed: Decimal | None = None
    if claimed_acres is not None and claimed_acres > 0 and measured is not None and measured > 0:
        diff_pct = (abs(measured - claimed_acres) / claimed_acres * Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if diff_pct > tol:
            dispute = True
            billed = None
        else:
            dispute = False
            billed = measured
    elif measured is not None and measured > 0:
        billed = measured

    return {
        "claimed_area_value": c_val,
        "claimed_unit": c_unit,
        "claimed_area_acres": claimed_acres,
        "measured_area_acres": measured,
        "area_source": source,
        "tolerance_pct": tol,
        "diff_pct": diff_pct,
        "billed_area_acres": billed,
        "area_dispute": dispute,
        "tolerance_band": (
            {
                "low_acres": str(
                    (measured * (Decimal("1") - tol / Decimal("100"))).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                ),
                "high_acres": str(
                    (measured * (Decimal("1") + tol / Decimal("100"))).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                ),
            }
            if measured is not None and measured > 0
            else None
        ),
    }
