"""Farmers, villages, unit conversion and group APIs (docs/05; F01/F08)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from apps.billing.selectors import resolve_rate
from apps.common.errors import ValidationFailed
from apps.farmers import services as farmer_services
from apps.farmers.models import FromUnit, UnitConversion
from apps.farmers.validators import validate_area_acres
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def bigha_factor(db):
    rows = {
        FromUnit.BIGHA: Decimal("0.25"),
        FromUnit.ACRE: Decimal("1.000000"),
        FromUnit.HECTARE: Decimal("2.471054"),
    }
    return [
        UnitConversion.objects.create(district="Indore", from_unit=unit, acres_per_unit=acres)
        for unit, acres in rows.items()
    ]


@pytest.fixture
def staff_client(manager):
    client = APIClient()
    client.force_authenticate(user=manager)
    return client


@pytest.fixture
def owner_client(owner):
    client = APIClient()
    client.force_authenticate(user=owner)
    return client


@pytest.fixture
def operator_client(operator_user):
    client = APIClient()
    client.force_authenticate(user=operator_user)
    return client


class TestUnitConversion:
    def test_district_default_bigha_factor(self, village, bigha_factor):
        conv = farmer_services.convert(Decimal("12"), "BIGHA", village)
        assert conv.acres == Decimal("3.00")
        assert conv.factor == Decimal("0.25")
        assert conv.source == "district_bigha"

    def test_village_override_wins_over_district(self, village, bigha_factor):
        village.bigha_acres = Decimal("0.30")
        village.save(update_fields=["bigha_acres"])
        conv = farmer_services.convert(Decimal("10"), "BIGHA", village)
        assert conv.acres == Decimal("3.00")  # 10 × 0.30
        assert conv.factor == Decimal("0.30")
        assert conv.source == "village_bigha"

    def test_to_acres_helper(self, village, bigha_factor):
        assert farmer_services.to_acres(8, "BIGHA", village) == Decimal("2.00")

    def test_missing_district_factor_is_field_error(self, village):
        with pytest.raises(ValidationFailed) as excinfo:
            farmer_services.convert(Decimal("2"), "BIGHA", village)
        assert "unit" in excinfo.value.fields

    def test_acre_uses_configured_district_factor(self, village, bigha_factor):
        conv = farmer_services.convert(Decimal("2.5"), "ACRE", village)
        assert conv.acres == Decimal("2.50")
        assert conv.source == "district_unit"

    def test_hectare_uses_configured_district_factor(self, village, bigha_factor):
        conv = farmer_services.convert(Decimal("2"), "HECTARE", village)
        assert conv.acres == Decimal("4.94")  # 2 × 2.471054 = 4.942108 → 4.94

    def test_area_over_500_acres_rejected(self):
        with pytest.raises(ValidationFailed) as excinfo:
            validate_area_acres(Decimal("500.01"), field="value")
        assert "value" in excinfo.value.fields

    def test_convert_endpoint_previews_acres(self, staff_client, village, bigha_factor):
        response = staff_client.get(
            f"/api/v1/units/convert?village={village.pk}&value=12&unit=BIGHA"
        )
        assert response.status_code == 200
        body = response.json()
        assert body["acres"] == "3.00"
        assert Decimal(body["factor"]) == Decimal("0.25")
        assert body["source"] == "district_bigha"

    def test_convert_endpoint_village_override(self, owner_client, village, bigha_factor):
        response = owner_client.patch(
            f"/api/v1/villages/{village.pk}", {"bigha_acres": "0.2000"}, format="json"
        )
        assert response.status_code == 200
        assert response.json()["bigha_acres"] == "0.2000"
        response = owner_client.get(
            f"/api/v1/units/convert?village={village.pk}&value=10&unit=BIGHA"
        )
        assert response.json()["acres"] == "2.00"
        assert response.json()["source"] == "village_bigha"


class TestFarmerApi:
    def test_create_farmer_and_lookup_by_phone(self, staff_client, village):
        response = staff_client.post(
            "/api/v1/farmers",
            {"name": "  Kisan Ram  ", "phone": "9812345678", "village_id": village.pk},
            format="json",
        )
        assert response.status_code == 201, response.content
        farmer = response.json()
        assert farmer["name"] == "Kisan Ram"
        assert farmer["village"]["id"] == village.pk

        lookup = staff_client.get("/api/v1/farmers/lookup?phone=9812345678")
        assert lookup.status_code == 200
        assert lookup.json()["id"] == farmer["id"]
        assert lookup.json()["fields"] == []

    def test_lookup_unknown_phone_is_404(self, staff_client):
        response = staff_client.get("/api/v1/farmers/lookup?phone=9812340000")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"

    def test_duplicate_phone_is_field_error(self, staff_client, farmer, village):
        response = staff_client.post(
            "/api/v1/farmers",
            {"name": "Another", "phone": farmer.phone, "village_id": village.pk},
            format="json",
        )
        assert response.status_code == 400
        body = response.json()["error"]
        assert body["code"] == "VALIDATION_ERROR"
        assert "phone" in body["fields"]

    def test_invalid_phone_is_field_error(self, staff_client, village):
        response = staff_client.post(
            "/api/v1/farmers",
            {"name": "Another", "phone": "12345", "village_id": village.pk},
            format="json",
        )
        assert response.status_code == 400
        assert "phone" in response.json()["error"]["fields"]

    def test_short_name_is_field_error(self, staff_client, village):
        response = staff_client.post(
            "/api/v1/farmers",
            {"name": "X", "phone": "9812345679", "village_id": village.pk},
            format="json",
        )
        assert response.status_code == 400
        assert "name" in response.json()["error"]["fields"]

    def test_list_and_patch_farmer(self, staff_client, farmer, field, village_b):
        listing = staff_client.get("/api/v1/farmers?search=Kisan")
        assert listing.status_code == 200
        assert listing.json()["count"] == 1
        assert listing.json()["results"][0]["field_count"] == 1

        patch = staff_client.patch(
            f"/api/v1/farmers/{farmer.pk}",
            {"name": "Kisan Ram Patel", "village_id": village_b.pk},
            format="json",
        )
        assert patch.status_code == 200
        assert patch.json()["name"] == "Kisan Ram Patel"
        assert patch.json()["village"]["id"] == village_b.pk

    def test_field_create_stores_acres_entered_and_factor(
        self, staff_client, farmer, village, bigha_factor
    ):
        response = staff_client.post(
            f"/api/v1/farmers/{farmer.pk}/fields",
            {"label": "South field", "value": "12", "unit": "BIGHA"},
            format="json",
        )
        assert response.status_code == 201, response.content
        body = response.json()
        assert body["area_acres"] == "3.00"
        assert body["entered_value"] == "12.0000"
        assert body["entered_unit"] == "BIGHA"
        assert body["factor_used"] == "0.250000"

    def test_duplicate_field_label_is_field_error(self, staff_client, farmer, field, bigha_factor):
        response = staff_client.post(
            f"/api/v1/farmers/{farmer.pk}/fields",
            {"label": field.label, "value": "4", "unit": "ACRE"},
            format="json",
        )
        assert response.status_code == 400
        assert "label" in response.json()["error"]["fields"]

    def test_village_bigha_patch_changes_preview(self, owner_client, village, bigha_factor):
        response = owner_client.patch(
            f"/api/v1/villages/{village.pk}", {"bigha_acres": "0.2000"}, format="json"
        )
        assert response.status_code == 200
        assert response.json()["bigha_acres"] == "0.2000"
        preview = owner_client.get(
            f"/api/v1/units/convert?village={village.pk}&value=10&unit=BIGHA"
        )
        assert preview.json()["acres"] == "2.00"

    def test_statement_returns_ledger_and_balances(self, staff_client, farmer):
        response = staff_client.get(f"/api/v1/farmers/{farmer.pk}/statement")
        assert response.status_code == 200
        body = response.json()
        assert body["balances"]["DUES"] == "0.00"
        assert body["entries"] == []

    def test_staff_only_farmer_endpoints(self, operator_client):
        assert operator_client.get("/api/v1/farmers").status_code == 403
        assert operator_client.get("/api/v1/villages").status_code == 403

    def test_unauthenticated_gets_401(self):
        assert APIClient().get("/api/v1/farmers").status_code == 401


class TestGroupsAndRates:
    def test_group_create_add_member_and_rates(
        self, staff_client, owner_client, farmer, village, service_types
    ):
        response = staff_client.post(
            "/api/v1/groups",
            {"name": "Sanwer Kisan Samuh", "leader_id": farmer.pk, "village_id": village.pk},
            format="json",
        )
        assert response.status_code == 201
        group_id = response.json()["id"]

        add = staff_client.post(
            f"/api/v1/groups/{group_id}/members", {"farmer_id": farmer.pk}, format="json"
        )
        assert add.status_code == 201

        put = owner_client.put(
            f"/api/v1/groups/{group_id}/rates",
            {
                "rates": [
                    {
                        "service_type": "TRACTOR_ROTAVATOR",
                        "rate": "950.00",
                        "valid_from": "2026-12-01",
                    }
                ]
            },
            format="json",
        )
        assert put.status_code == 200, put.content
        assert put.json()["rates"][0]["rate"] == "950.00"

        rate, source = resolve_rate(
            farmer, service_types["TRACTOR_ROTAVATOR"], on_date=date(2026, 12, 5)
        )
        assert (rate, source) == (Decimal("950.00"), "group")
        # Before valid_from → base rate.
        rate, source = resolve_rate(
            farmer, service_types["TRACTOR_ROTAVATOR"], on_date=date(2026, 11, 30)
        )
        assert source == "base"
        # Another service falls back to base.
        _, source = resolve_rate(farmer, service_types["COMBINE"], on_date=date(2026, 12, 5))
        assert source == "base"

    def test_groups_list_has_member_counts(self, staff_client, farmer):
        create = staff_client.post("/api/v1/groups", {"name": "Mhow Group"}, format="json")
        group_id = create.json()["id"]
        staff_client.post(
            f"/api/v1/groups/{group_id}/members", {"farmer_id": farmer.pk}, format="json"
        )
        listing = staff_client.get("/api/v1/groups")
        assert listing.status_code == 200
        group = next(g for g in listing.json() if g["id"] == group_id)
        assert group["member_count"] == 1

    def test_operator_cannot_create_group(self, operator_client):
        assert (
            operator_client.post("/api/v1/groups", {"name": "No"}, format="json").status_code == 403
        )

    def test_village_list_returns_villages(self, staff_client, village, village_b):
        response = staff_client.get("/api/v1/villages")
        assert response.status_code == 200
        names = {row["name"] for row in response.json()}
        assert {village.name, village_b.name} <= names
