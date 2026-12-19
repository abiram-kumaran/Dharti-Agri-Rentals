"""Read side for small tools: inventory, checkouts and the overdue board."""

from __future__ import annotations

from datetime import datetime

from apps.tools.models import ToolCheckout, ToolItem
from apps.tools.services import days_late_between
from django.db.models import QuerySet
from django.utils import timezone


def list_tools(*, status: str | None = None, tool_type: str | None = None) -> QuerySet[ToolItem]:
    qs = ToolItem.objects.all().order_by("asset_code")
    if status:
        qs = qs.filter(status=status)
    if tool_type:
        qs = qs.filter(tool_type=tool_type)
    return qs


def get_tool(pk) -> ToolItem | None:
    return ToolItem.objects.filter(pk=pk).first()


def get_checkout(pk) -> ToolCheckout | None:
    return (
        ToolCheckout.objects.select_related(
            "tool",
            "farmer__village",
            "checked_out_by",
            "checked_in_by",
            "invoice",
        )
        .filter(pk=pk)
        .first()
    )


def list_checkouts(
    *,
    overdue: bool = False,
    farmer_id: int | None = None,
    tool_id: int | None = None,
    now: datetime | None = None,
) -> QuerySet[ToolCheckout]:
    qs = ToolCheckout.objects.select_related(
        "tool",
        "farmer__village",
        "checked_out_by",
        "checked_in_by",
        "invoice",
    )
    if farmer_id:
        qs = qs.filter(farmer_id=farmer_id)
    if tool_id:
        qs = qs.filter(tool_id=tool_id)
    if overdue:
        moment = now or timezone.now()
        return qs.filter(in_at__isnull=True, due_at__lt=moment).order_by("due_at", "id")
    return qs.order_by("-out_at", "-id")


def overdue_board(*, now: datetime | None = None) -> list[dict]:
    """Dashboard widget rows: tool, farmer, village, days late."""
    moment = now or timezone.now()
    rows = []
    for checkout in list_checkouts(overdue=True, now=moment):
        days = days_late_between(checkout.due_at, moment)
        rows.append(
            {
                "checkout_id": checkout.pk,
                "tool": {
                    "id": checkout.tool_id,
                    "asset_code": checkout.tool.asset_code,
                    "tool_type": checkout.tool.tool_type,
                },
                "farmer": {
                    "id": checkout.farmer_id,
                    "name": checkout.farmer.name,
                    "phone": checkout.farmer.phone,
                },
                "village": (checkout.farmer.village.name if checkout.farmer.village_id else None),
                "due_at": checkout.due_at.isoformat(),
                "days_late": days,
            }
        )
    return rows
