#!/usr/bin/env python
"""Race test (T1, docs/08): 50 threads try to grab the same slot.

    python scripts/race_test.py          # or `make race` from the repo root

Each thread opens its own PostgreSQL connection (Django closes it in the worker), waits at
a barrier, then calls ``scheduling.services.confirm_assignment`` for the same booking,
tractor, rotavator, operator and 06:00-09:00 slot. Expected: exactly 1 winner and 49 ×
409 ``SLOT_TAKEN`` (the losers see the friendly service check; the DB EXCLUDE constraints
are the final guard — see ``apps/scheduling/tests/test_db_constraints.py``).
"""

from __future__ import annotations

import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from apps.catalog.models import Machine, Operator, ServiceType  # noqa: E402
from apps.farmers.models import Farmer, Field, Village  # noqa: E402
from apps.scheduling.models import Assignment, Booking  # noqa: E402
from apps.scheduling.services import SlotTakenError, confirm_assignment  # noqa: E402
from django.conf import settings  # noqa: E402
from django.db import connection  # noqa: E402
from django.utils import timezone  # noqa: E402

THREADS = 50
ZONE = ZoneInfo(settings.TIME_ZONE)
RACE_NOTES = "Race test booking (scripts/race_test.py)"


def _next_slot() -> tuple[datetime, datetime]:
    """Use a future slot (+14 days) so the race test doesn't collide with seeded demo days."""
    day = timezone.localdate() + timedelta(days=14)
    start = datetime.combine(day, time(6, 0), tzinfo=ZONE)
    return start, start + timedelta(hours=3)


def _ensure_fixtures() -> tuple[Booking, Machine, Machine, Operator, datetime, datetime]:
    """Pick (or create) a clean booking + tractor + rotavator + operator for the race."""
    tractors = list(
        Machine.objects.filter(machine_type="TRACTOR", status="AVAILABLE").order_by("asset_code")
    )
    rotavators = list(
        Machine.objects.filter(machine_type="ROTAVATOR", status="AVAILABLE").order_by("asset_code")
    )
    operators = list(Operator.objects.filter(is_active=True).order_by("name", "id"))
    if not (tractors and rotavators and operators and Village.objects.exists()):
        print("SKIP: run `make seed` first (need a village, tractor, rotavator and operator).")
        raise SystemExit(0)
    village = Village.objects.first()
    service_type = ServiceType.objects.get(code="TRACTOR_ROTAVATOR")
    farmer, _ = Farmer.objects.get_or_create(
        phone="9000000001", defaults={"name": "Race Test Farmer", "village": village}
    )
    field, _ = Field.objects.get_or_create(
        farmer=farmer,
        label="Race Field",
        defaults={
            "village": village,
            "area_acres": "3.00",
            "entered_value": "3",
            "entered_unit": "ACRE",
            "factor_used": "1.000000",
        },
    )
    # Clean up any earlier race run so the script is repeatable (`make race` twice in a row).
    old_bookings = Booking.objects.filter(farmer=farmer, notes=RACE_NOTES)
    Assignment.objects.filter(booking__in=old_bookings).delete()
    old_bookings.delete()

    start, end = _next_slot()
    booking = Booking.objects.create(
        farmer=farmer,
        field=field,
        service_type=service_type,
        window_start=start,
        window_end=end,
        est_acres="3.00",
        est_hours="3.00",
        status="REQUESTED",
        notes=RACE_NOTES,
    )
    return booking, tractors[0], rotavators[0], operators[0], start, end


def _attempt(booking_id, machine_id, implement_id, operator_id, start, end, barrier):
    try:
        barrier.wait(timeout=30)
        confirm_assignment(
            booking=booking_id,
            machine=machine_id,
            implement=implement_id,
            operator=operator_id,
            work_start=start,
            work_end=end,
        )
        return "ok"
    except SlotTakenError:
        return "slot_taken"
    except Exception as exc:  # noqa: BLE001 - the harness reports every failure kind
        return f"error:{exc.__class__.__name__}"
    finally:
        connection.close()


def main() -> int:
    booking, tractor, rotavator, operator, start, end = _ensure_fixtures()
    print(
        f"Race: {THREADS} threads → booking #{booking.token_no}, "
        f"{tractor.asset_code} + {rotavator.asset_code}, operator {operator.name}, "
        f"{start.astimezone(ZONE):%d-%m-%Y %H:%M}–{end.astimezone(ZONE):%H:%M} IST"
    )
    barrier = threading.Barrier(THREADS)
    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        futures = [
            pool.submit(
                _attempt,
                booking.pk,
                tractor.pk,
                rotavator.pk,
                operator.pk,
                start,
                end,
                barrier,
            )
            for _ in range(THREADS)
        ]
        results = [f.result() for f in futures]

    ok = results.count("ok")
    taken = results.count("slot_taken")
    errors = [r for r in results if r.startswith("error:")]
    booking.refresh_from_db()
    assignment_count = Assignment.objects.filter(booking=booking).count()
    print(
        f"Results: winners={ok} slot_taken={taken} errors={len(errors)} "
        f"booking_status={booking.status} assignments={assignment_count}"
    )
    if errors:
        print("Error kinds:", sorted(set(errors)))
    if ok == 1 and taken == THREADS - 1 and assignment_count == 1:
        print("PASS: exactly 1 winner, 49 × 409 SLOT_TAKEN, 1 DB assignment — no double booking.")
        return 0
    print("FAIL: expected exactly 1 winner and the rest SLOT_TAKEN.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
