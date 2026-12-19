"""Farmer/field/village DB constraints (docs/03 [farmers])."""

from __future__ import annotations

import pytest
from apps.farmers.models import Farmer, Field, FromUnit, TravelTime, UnitConversion, Village
from django.db import IntegrityError, transaction

pytestmark = pytest.mark.django_db


class TestField:
    def test_area_must_be_positive(self, farmer, village):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            Field.objects.create(farmer=farmer, village=village, label="Bad", area_acres="0.00")
        assert "field_area_range" in str(excinfo.value)

    def test_area_capped_at_500_acres(self, farmer, village):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            Field.objects.create(farmer=farmer, village=village, label="Huge", area_acres="500.01")
        assert "field_area_range" in str(excinfo.value)

    def test_label_unique_per_farmer(self, farmer, field, village):
        with pytest.raises(IntegrityError), transaction.atomic():
            Field.objects.create(
                farmer=farmer, village=village, label=field.label, area_acres="1.00"
            )

    def test_12_bigha_at_quarter_acre_is_3_acres(self):
        from decimal import Decimal

        factor = UnitConversion.objects.create(
            district="Indore", from_unit=FromUnit.BIGHA, acres_per_unit=Decimal("0.25")
        )
        assert Decimal("12") * factor.acres_per_unit == Decimal("3.00")


class TestFarmer:
    def test_phone_format_enforced_by_db(self, village, farmer):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            Farmer.objects.create(name="Bad", phone="1234567890", village=village)
        assert "farmer_phone_format" in str(excinfo.value)

    def test_phone_unique(self, village, farmer):
        with pytest.raises(IntegrityError), transaction.atomic():
            Farmer.objects.create(name="Dup", phone=farmer.phone, village=village)

    def test_name_min_length(self, village):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            Farmer.objects.create(name="X", phone="9000000099", village=village)
        assert "farmer_name_length" in str(excinfo.value)


class TestVillageAndConversion:
    def test_village_bigha_override_must_be_positive(self):
        with pytest.raises(IntegrityError), transaction.atomic():
            Village.objects.create(name="Zero", district="Indore", bigha_acres="0")

    def test_village_unique_name_district(self, village):
        with pytest.raises(IntegrityError), transaction.atomic():
            Village.objects.create(name=village.name, district=village.district)

    def test_unit_conversion_factor_positive(self):
        with pytest.raises(IntegrityError), transaction.atomic():
            UnitConversion.objects.create(district="Ujjain", from_unit="BIGHA", acres_per_unit="0")

    def test_travel_time_self_pair_rejected(self, village):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            TravelTime.objects.create(from_village=village, to_village=village, minutes=5)
        assert "travel_from_ne_to" in str(excinfo.value)
