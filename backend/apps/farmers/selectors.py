"""Read helpers for farmers & villages."""

from __future__ import annotations

from decimal import Decimal

from apps.billing.models import LedgerAccount, LedgerEntry
from apps.farmers.models import Farmer, FarmerGroup, Field, Village
from django.db.models import Count, Q, QuerySet, Sum


def list_villages() -> QuerySet[Village]:
    return Village.objects.all().order_by("name")


def get_village(village_id) -> Village | None:
    return Village.objects.filter(pk=village_id).first()


def list_farmers(*, search: str | None = None) -> QuerySet[Farmer]:
    qs = Farmer.objects.select_related("village").annotate(field_count=Count("fields"))
    if search:
        qs = qs.filter(Q(name__icontains=search) | Q(phone__startswith=search))
    return qs.order_by("name", "id")


def get_farmer(farmer_id) -> Farmer | None:
    return Farmer.objects.select_related("village").filter(pk=farmer_id).first()


def farmer_by_phone(phone: str) -> Farmer | None:
    if not phone:
        return None
    return Farmer.objects.select_related("village").filter(phone=phone).first()


def list_fields(farmer: Farmer) -> QuerySet[Field]:
    return Field.objects.filter(farmer=farmer).select_related("village").order_by("label")


def list_groups() -> QuerySet[FarmerGroup]:
    return (
        FarmerGroup.objects.select_related("leader", "village")
        .annotate(member_count=Count("members"))
        .order_by("name")
    )


def farmer_statement(farmer: Farmer) -> dict:
    """Farmer khata = append-only ledger rows + balances per account (read-only)."""
    rows = list(
        LedgerEntry.objects.filter(farmer=farmer)
        .select_related("created_by")
        .order_by("created_at", "id")
    )
    balances: dict[str, Decimal] = {}
    for account in LedgerAccount.values:
        total = LedgerEntry.objects.filter(farmer=farmer, account=account).aggregate(
            s=Sum("amount")
        )["s"]
        balances[account] = total or Decimal("0.00")
    return {"farmer": farmer, "entries": rows, "balances": balances}
