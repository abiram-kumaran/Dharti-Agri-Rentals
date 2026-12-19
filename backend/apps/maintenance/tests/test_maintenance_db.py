"""Maintenance/parts DB constraints (F20 hygiene; full concurrency test lands with PB)."""

from __future__ import annotations

import pytest
from apps.maintenance.models import SparePart
from django.db import IntegrityError, transaction

pytestmark = pytest.mark.django_db


class TestSparePartConstraints:
    def test_qty_on_hand_never_negative(self):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            SparePart.objects.create(name="Belt", part_no="BLT-01", qty_on_hand=-1)
        assert "sparepart_qty_gte_0" in str(excinfo.value)

    def test_reorder_level_non_negative(self):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            SparePart.objects.create(name="Belt", part_no="BLT-01", qty_on_hand=0, reorder_level=-5)
        assert "sparepart_reorder_gte_0" in str(excinfo.value)

    def test_zero_qty_allowed(self):
        part = SparePart.objects.create(name="Belt", part_no="BLT-01", qty_on_hand=0)
        assert part.qty_on_hand == 0

    def test_part_no_unique(self):
        SparePart.objects.create(name="Belt", part_no="BLT-01", qty_on_hand=1)
        with pytest.raises(IntegrityError), transaction.atomic():
            SparePart.objects.create(name="Belt 2", part_no="BLT-01", qty_on_hand=1)
