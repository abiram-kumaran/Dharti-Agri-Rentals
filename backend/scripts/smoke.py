"""Golden-flow smoke test (PE Phase 0).

Runs inside a database transaction that is ALWAYS rolled back at the end, so it is safe to run
against a seeded database without mutating it. Exits 0 if all golden flows pass.

Usage:
    make smoke
    backend/.venv/bin/python backend/scripts/smoke.py
"""

from __future__ import annotations

import io
import os
import sys
import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from apps.accounts.models import Role, User  # noqa: E402
from apps.billing.models import Invoice, LedgerAccount, LedgerEntry  # noqa: E402
from apps.billing.services import farmer_dues_balance  # noqa: E402
from apps.catalog.models import Machine, Operator, ServiceType  # noqa: E402
from apps.farmers.models import Farmer, Field, Village  # noqa: E402
from apps.notifications.models import Outbox  # noqa: E402
from apps.operations.models import Job  # noqa: E402
from apps.operations.services import confirm_job, finish_job, start_job  # noqa: E402
from apps.scheduling.allocator import ZONE  # noqa: E402
from apps.scheduling.selectors import queue  # noqa: E402
from apps.scheduling.services import SlotTakenError, confirm_assignment, create_booking  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.db import DatabaseError, connection, transaction  # noqa: E402
from django.utils import timezone  # noqa: E402
from PIL import Image  # noqa: E402


def _make_png(name: str) -> SimpleUploadedFile:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(15, 60, 101)).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


class _Rollback(Exception):
    pass


def main() -> int:
    checks: list[tuple[str, str]] = []
    try:
        with transaction.atomic():
            # Ensure isolated smoke fixtures exist inside the rolled-back tx.
            owner, _ = User.objects.get_or_create(
                phone="9876599901",
                defaults={"name": "Smoke Owner", "role": Role.OWNER, "is_active": True},
            )
            op_user, _ = User.objects.get_or_create(
                phone="9876599902",
                defaults={"name": "Smoke Operator", "role": Role.OPERATOR, "is_active": True},
            )
            village, _ = Village.objects.get_or_create(
                name="SmokeVille", district="Indore", defaults={"bigha_acres": Decimal("0.2500")}
            )
            farmer = Farmer.objects.create(name="Smoke Kisan", phone="9876599903", village=village)
            field = Field.objects.create(
                farmer=farmer, village=village, label="North", area_acres=Decimal("3.00")
            )
            service, _ = ServiceType.objects.get_or_create(
                code=ServiceType.Code.TRACTOR_ROTAVATOR,
                defaults={
                    "name": "Tractor + Rotavator",
                    "name_hi": "ट्रैक्टर + रोटावेटर",
                    "pricing_unit": ServiceType.PricingUnit.HOUR,
                    "base_rate": Decimal("1000.00"),
                    "needs_power_unit": True,
                    "implement_type": ServiceType.ImplementType.ROTAVATOR,
                    "needs_operator": True,
                    "est_acres_per_hour": Decimal("1.000"),
                },
            )
            tractor = Machine.objects.create(
                asset_code="SMK-T1",
                kind=Machine.Kind.POWER_UNIT,
                machine_type=Machine.MachineType.TRACTOR,
                engine_hours=Decimal("100.00"),
                service_interval_hours=Decimal("250.00"),
                last_service_hours=Decimal("50.00"),
                home_village=village,
            )
            rotavator = Machine.objects.create(
                asset_code="SMK-R1",
                kind=Machine.Kind.IMPLEMENT,
                machine_type=Machine.MachineType.ROTAVATOR,
                home_village=village,
            )
            operator = Operator.objects.create(
                user=op_user, name="Smoke Op", hourly_wage=Decimal("120.00"), home_village=village
            )

            day = (timezone.now().astimezone(ZONE) + timedelta(days=2)).date()
            w_start = datetime.combine(day, time(8, 0), tzinfo=ZONE)
            w_end = datetime.combine(day, time(16, 0), tzinfo=ZONE)

            # 1. Create booking (two bookings for queue order check; auto_allocate=False so
            #    smoke explicitly tests confirm_assignment + conflict rejection + queue order).
            b1 = create_booking(
                farmer=farmer,
                field=field,
                service_type=service,
                window_start=w_start,
                window_end=w_end,
                est_hours=Decimal("2.0"),
                auto_allocate=False,
                actor=owner,
            )["booking"]
            b2 = create_booking(
                farmer=farmer,
                field=field,
                service_type=service,
                window_start=w_start,
                window_end=w_end,
                est_hours=Decimal("2.0"),
                auto_allocate=False,
                actor=owner,
            )["booking"]
            checks.append(("create_booking", f"OK (tokens #{b1.token_no}, #{b2.token_no})"))

            # 2. Confirm assignment
            a1 = confirm_assignment(
                booking=b1,
                machine=tractor,
                implement=rotavator,
                operator=operator,
                work_start=w_start,
                work_end=w_start + timedelta(hours=2),
                actor=owner,
            )
            checks.append(("confirm_assignment", f"OK (assignment #{a1.pk})"))

            # 3. Conflicting assignment rejected by DB exclusion guard
            rejected = False
            try:
                with transaction.atomic():
                    confirm_assignment(
                        booking=b2,
                        machine=tractor,
                        implement=rotavator,
                        operator=operator,
                        work_start=w_start + timedelta(hours=1),
                        work_end=w_start + timedelta(hours=3),
                        actor=owner,
                    )
            except SlotTakenError:
                rejected = True
            assert rejected, "Conflicting assignment was NOT rejected!"
            checks.append(("conflict_rejected", "OK (SlotTakenError raised)"))

            # 4. Queue order check
            q = queue(service=ServiceType.Code.TRACTOR_ROTAVATOR)
            tokens = [row["token_no"] for row in q if row["token_no"] in {b1.token_no, b2.token_no}]
            assert tokens == [b1.token_no, b2.token_no], f"Unexpected queue order: {tokens}"
            checks.append(("queue_order", f"OK ({tokens})"))

            # 5. Operator job complete -> bill -> ledger -> outbox
            dues_before = farmer_dues_balance(farmer)
            job = start_job(
                assignment=a1,
                client_uuid=uuid.uuid4(),
                start_hour_meter=Decimal("100.00"),
                client_recorded_at=w_start,
                start_meter_photo=_make_png("start.png"),
                actor=op_user,
            )
            job = finish_job(
                job=job,
                end_hour_meter=Decimal("102.00"),
                recorded_area_acres=Decimal("3.00"),
                ended_at=w_start + timedelta(hours=2),
                finish_photo=_make_png("finish.png"),
                actor=op_user,
            )
            job = confirm_job(
                job=job,
                method=Job.ConfirmMethod.STAFF_OVERRIDE,
                reason="Smoke test farmer verbal confirmation",
                actor=owner,
            )
            # Clean up uploaded smoke photos from MEDIA_ROOT
            for ffield in (job.start_meter_photo, job.finish_photo):
                if ffield and ffield.name:
                    try:
                        ffield.storage.delete(ffield.name)
                    except OSError:
                        pass
            inv = Invoice.objects.get(job=job)
            assert inv.total == Decimal("2000.00"), f"Unexpected invoice total: {inv.total}"
            dues_after = farmer_dues_balance(farmer)
            assert dues_after - dues_before == inv.total, (
                f"Ledger delta mismatch: {dues_after - dues_before} vs {inv.total}"
            )
            bill_msg = Outbox.objects.filter(
                farmer=farmer, template_code="BILL", dedupe_key=f"bill:invoice:{inv.pk}"
            ).first()
            assert bill_msg is not None, "BILL outbox message missing"
            tractor.refresh_from_db()
            assert tractor.engine_hours == Decimal("102.00"), "Machine engine_hours not updated"
            checks.append(
                (
                    "job_to_bill_ledger_outbox",
                    f"OK ({inv.invoice_no}, ₹{inv.total}, dues+{dues_after - dues_before})",
                )
            )

            # 6. Ledger immutability trigger
            entry = LedgerEntry.objects.filter(farmer=farmer, account=LedgerAccount.DUES).first()
            assert entry is not None
            immutable = False
            try:
                with transaction.atomic(), connection.cursor() as cur:
                    cur.execute(
                        "UPDATE billing_ledgerentry SET amount = 0 WHERE id = %s", [entry.pk]
                    )
            except DatabaseError:
                immutable = True
            assert immutable, "Ledger trigger failed to block UPDATE!"
            checks.append(("ledger_immutable", "OK (UPDATE blocked by DB trigger)"))

            raise _Rollback()
    except _Rollback:
        pass

    print("SMOKE TEST BASELINE PASSED (rolled back cleanly):")
    for name, status in checks:
        print(f"  [PASS] {name}: {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
