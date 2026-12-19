"""Billing read helpers (P0/PA share: rate resolution hook used by scheduling + group rates)."""

from __future__ import annotations

from datetime import date

from apps.catalog.models import GroupRate, ServiceType
from django.db.models import Q


def resolve_rate(
    farmer, service_type: ServiceType, on_date: date | None = None, group=None
) -> tuple[object, str]:
    """Group-rate hook (docs/04 §4.1): group rate valid on the job date else base rate.

    Returns ``(rate, source)`` where source is ``"group"`` or ``"base"``. C's pricing
    engine (`price_job`) builds on this selector; scheduling only links the group.
    """
    on_date = on_date or date.today()
    if group is None:
        membership = farmer.group_memberships.select_related("group").first()
        group = membership.group if membership else None
    if group is not None:
        row = (
            GroupRate.objects.filter(
                group=group, service_type=service_type, valid_from__lte=on_date
            )
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=on_date))
            .order_by("-valid_from")
            .first()
        )
        if row is not None:
            return row.rate, "group"
    return service_type.base_rate, "base"
