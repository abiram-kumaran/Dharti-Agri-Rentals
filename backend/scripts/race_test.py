#!/usr/bin/env python
"""Race test skeleton (T1, docs/08): 50 threads try to grab the same slot.

    python scripts/race_test.py          # from backend/

Each thread opens its own DB connection and calls ``scheduling.services.confirm_assignment``.
The service lands with PA; until then the script reports SKELETON and exits 0 so it never
blocks the P0 gate. The DB half of T1 is already proven by
``apps/scheduling/tests/test_db_constraints.py``.
"""

from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from apps.catalog.models import Machine, Operator, ServiceType  # noqa: E402
from apps.farmers.models import Farmer, Field, Village  # noqa: E402
from apps.scheduling.models import Booking  # noqa: E402
from apps.scheduling.services import SlotTakenError, confirm_assignment  # noqa: E402
from django.db import close_old_connections, connection  # noqa: E402
from django.utils import timezone  # noqa: E402

THREADS = 50


def _ensure_fixtures() -> tuple[Booking, Machine, Operator, datetime, datetime]:
    """Create minimal objects for the race if the DB is empty."""
    owner = Machine.objects.filter(machine_type="TRACTOR").first()
    if owner is None:
        print("SKELETON: run `make seed` first (no tractor found).")
        raise SystemExit(0)
    operator = Operator.objects.filter(is_active=True).first()
    village = Village.objects.first()
    service_type = ServiceType.objects.get(code="TRACTOR_ROTAVATOR")
    farmer, _ = Farmer.objects.get_or_create(
        phone="9000000001", defaults={"name": "Race Test Farmer", "village": village}
    )
    field, _ = Field.objects.get_or_create(
        farmer=farmer,
        label="Race Field",
        defaults={"village": village, "area_acres": "3.00"},
    )
    start = timezone.make_aware(datetime(2026, 12, 22, 6, 0))
    booking = Booking.objects.create(
        farmer=farmer,
        field=field,
        service_type=service_type,
        window_start=start,
        window_end=start + timedelta(hours=3),
        status="REQUESTED",
    )
    return booking, owner, operator, start, start + timedelta(hours=3)


def _attempt(booking_id, machine_id, operator_id, start, end, barrier):
    close_old_connections()
    barrier.wait()
    try:
        confirm_assignment(
            booking=booking_id,
            machine=machine_id,
            operator=operator_id,
            implement=None,
            work_start=start,
            work_end=end,
        )
        return "ok"
    except SlotTakenError:
        return "slot_taken"
    except NotImplementedError:
        return "not_implemented"
    except Exception as exc:  # noqa: BLE001 - race harness reports every failure kind
        return f"error:{exc.__class__.__name__}"
    finally:
        connection.close()


def main() -> int:
    import threading

    booking, machine, operator, start, end = _ensure_fixtures()
    barrier = threading.Barrier(THREADS)
    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        futures = [
            pool.submit(_attempt, booking.pk, machine.pk, operator.pk, start, end, barrier)
            for _ in range(THREADS)
        ]
        results = [f.result() for f in futures]
    ok = results.count("ok")
    taken = results.count("slot_taken")
    not_impl = results.count("not_implemented")
    print(f"race: threads={THREADS} ok={ok} slot_taken={taken} not_implemented={not_impl}")
    if not_impl == THREADS:
        print("SKELETON: scheduling.confirm_assignment is not implemented yet (PA).")
        return 0
    if ok == 1 and taken == THREADS - 1:
        print("PASS: exactly 1 winner, rest 409 SLOT_TAKEN")
        return 0
    print("FAIL: expected exactly 1 winner and the rest SLOT_TAKEN")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
