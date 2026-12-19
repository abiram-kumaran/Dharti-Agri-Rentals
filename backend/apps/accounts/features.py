"""Feature flag helpers for PE differentiator modules (all default OFF)."""

from __future__ import annotations

from django.conf import settings

FEATURE_FLAG_NAMES: tuple[str, ...] = (
    "FEATURE_CAPACITY_PLANNER",
    "FEATURE_FAIRNESS_LEDGER",
    "FEATURE_REPLAN",
    "FEATURE_AREA_LEDGER",
    "FEATURE_ODOO_EXPORT",
)


def is_feature_enabled(name: str) -> bool:
    """Return True only when the named feature flag is explicitly enabled in settings."""
    if name not in FEATURE_FLAG_NAMES:
        raise ValueError(f"Unknown feature flag: {name}")
    return bool(getattr(settings, name, False))


def get_feature_flags() -> dict[str, bool]:
    """Return current boolean state for all differentiator feature flags."""
    return {name: bool(getattr(settings, name, False)) for name in FEATURE_FLAG_NAMES}
