"""Rich deterministic Indore farmers, groups, history & 6 demo scenarios (docs/07)."""

from __future__ import annotations

import io
import random
import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal

from apps.accounts.models import User
from apps.billing.models import (
    Invoice,
    InvoiceLine,
    LedgerAccount,
    LedgerEntry,
    LedgerEntryType,
    OperatorTimeEntry,
    Payment,
)
from apps.catalog.models import GroupRate, Machine, Operator, OperatorUnavailability, ServiceType
from apps.common.money import quantize_money
from apps.farmers.models import Farmer, FarmerGroup, Field, FromUnit, GroupMember, Village
from apps.maintenance.models import Breakdown, Loan, ServiceRecord, SparePart, SubsidyClaim
from apps.notifications.models import Outbox
from apps.notifications.services import enqueue
from apps.operations.models import FuelLog, Job
from apps.scheduling.allocator import ZONE
from apps.scheduling.models import Assignment, Booking, IntakeRequest
from apps.scheduling.services import run_allocator
from apps.tools.models import Condition, ToolCheckout, ToolItem
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont
from psycopg.types.range import Range

SEED = 2612

FIRST_NAMES = [
    "Ramesh",
    "Suresh",
    "Mahesh",
    "Rajesh",
    "Dinesh",
    "Kamlesh",
    "Mukesh",
    "Naresh",
    "Ganesh",
    "Prakash",
    "Ashok",
    "Vinod",
    "Manoj",
    "Sanjay",
    "Vijay",
    "Ajay",
    "Rakesh",
    "Kailash",
    "Govind",
    "Mohan",
    "Shyam",
    "Ram",
    "Lakshman",
    "Bharat",
    "Sunil",
    "Anil",
    "Dilip",
    "Pankaj",
    "Deepak",
    "Nitin",
    "Rohit",
    "Amit",
    "Harish",
    "Jagdish",
    "Kishore",
    "Babulal",
    "Shantilal",
    "Ratanlal",
    "Gopal",
    "Devendra",
    "Savita",
    "Kavita",
    "Sunita",
    "Rekha",
    "Geeta",
    "Sita",
    "Anita",
    "Meena",
    "Sharda",
    "Kamla",
    "Radha",
    "Lakshmi",
    "Puja",
    "Seema",
    "Kiran",
    "Usha",
]
LAST_NAMES = [
    "Patidar",
    "Verma",
    "Sharma",
    "Yadav",
    "Chouhan",
    "Rathore",
    "Solanki",
    "Meena",
    "Patel",
    "Thakur",
    "Jat",
    "Gurjar",
    "Parmar",
    "Prajapati",
    "Malviya",
    "Joshi",
    "Tiwari",
    "Dubey",
    "Shukla",
    "Bairagi",
    "Dangi",
    "Sen",
    "Panchal",
    "Tomar",
]


def _ist(d, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(d, time(hour, minute), tzinfo=ZONE)


def _rng(start: datetime, end: datetime) -> Range:
    return Range(start, end, bounds="[)")


def _make_phone(idx: int) -> str:
    return f"91{idx:08d}"


def _gen_sample_photo(label: str, seed_val: int) -> SimpleUploadedFile:
    """Generate a minimal 320x240 JPEG with label text for demo/testing."""
    img = Image.new("RGB", (320, 240), color=(240, 240, 245))
    draw = ImageDraw.Draw(img)
    # Use default font; production can use custom font if needed
    try:
        # Try system font
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 20)
    except OSError:
        # Fallback to PIL default
        font = ImageFont.load_default()
    draw.text((20, 100), label, fill=(60, 60, 80), font=font)
    # Add a unique colored rectangle based on seed for variety
    color = ((seed_val * 73) % 256, (seed_val * 137) % 256, (seed_val * 211) % 256)
    draw.rectangle([10, 10, 60, 60], fill=color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    buf.seek(0)
    return SimpleUploadedFile(
        f"{label.replace(' ', '_')}.jpg", buf.read(), content_type="image/jpeg"
    )


@transaction.atomic
def seed_farmers_and_groups(
    villages: list[Village], services: dict[str, ServiceType], *, count: int
) -> tuple[list[Farmer], dict[str, list[Field]], list[FarmerGroup]]:
    if Farmer.objects.count() >= count:
        farmers = list(Farmer.objects.select_related("village").order_by("id")[:count])
        fields_by_farmer: dict[str, list[Field]] = {}
        for f in Field.objects.all():
            fields_by_farmer.setdefault(str(f.farmer_id), []).append(f)
        return farmers, fields_by_farmer, list(FarmerGroup.objects.all())

    rng = random.Random(SEED + 10)  # noqa: S311
    existing_phones = set(Farmer.objects.values_list("phone", flat=True))
    # Zipf-ish distribution favoring the first villages (Sanwer, Depalpur, Hatod, etc.)
    weights = [1.0 / ((i + 1) ** 0.75) for i in range(len(villages))]

    new_farmers = []
    for i in range(1, count + 1):
        phone = _make_phone(i)
        if phone in existing_phones:
            continue
        village = rng.choices(villages, weights=weights, k=1)[0]
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        new_farmers.append(Farmer(name=name, phone=phone, village=village, language="hi"))
    Farmer.objects.bulk_create(new_farmers, batch_size=500, ignore_conflicts=True)

    farmers = list(Farmer.objects.select_related("village").order_by("id"))
    existing_field_farmers = set(Field.objects.values_list("farmer_id", flat=True))
    field_labels = ["North Plot", "Roadside Field", "Canal Plot", "Well Field", "East Plot"]
    new_fields = []
    for farmer in farmers:
        if farmer.id in existing_field_farmers:
            continue
        n_fields = rng.choices([1, 2, 3], weights=[0.5, 0.35, 0.15], k=1)[0]
        for j in range(n_fields):
            area = round(min(12.0, max(0.5, rng.lognormvariate(0.9, 0.55))), 2)
            area_dec = Decimal(str(area))
            if rng.random() < 0.15:
                factor = farmer.village.bigha_acres or Decimal("0.250000")
                bigha_val = (area_dec / factor).quantize(Decimal("0.01"))
                new_fields.append(
                    Field(
                        farmer=farmer,
                        village=farmer.village,
                        label=field_labels[j % len(field_labels)],
                        area_acres=(bigha_val * factor).quantize(Decimal("0.01")),
                        entered_value=bigha_val,
                        entered_unit=FromUnit.BIGHA,
                        factor_used=factor,
                    )
                )
            else:
                new_fields.append(
                    Field(
                        farmer=farmer,
                        village=farmer.village,
                        label=field_labels[j % len(field_labels)],
                        area_acres=area_dec,
                        entered_value=area_dec,
                        entered_unit=FromUnit.ACRE,
                        factor_used=Decimal("1.000000"),
                    )
                )
    Field.objects.bulk_create(new_fields, batch_size=1000)

    fields_by_farmer = {}
    for f in Field.objects.all():
        fields_by_farmer.setdefault(str(f.farmer_id), []).append(f)

    # 6 Farmer groups incl. "Sanwer Sarpanch Group" (20 families, SEED_DRILL ₹850/acre)
    group_specs = [
        ("Sanwer Sarpanch Group", "Sanwer", Decimal("850.00")),
        ("Depalpur Kisan Sangh", "Depalpur", Decimal("860.00")),
        ("Hatod Soybean Collective", "Hatod", Decimal("870.00")),
        ("Betma Mandi Group", "Betma", Decimal("875.00")),
        ("Mhow Vegetable Co-op", "Mhow", Decimal("880.00")),
        ("Kampel Progress Farmers", "Kampel", Decimal("875.00")),
    ]
    village_map = {v.name: v for v in villages}
    groups = []
    today = timezone.localdate()
    for gname, vname, seed_rate in group_specs:
        v = village_map.get(vname, villages[0])
        candidates = [f for f in farmers if f.village_id == v.id] or farmers[:20]
        grp, _ = FarmerGroup.objects.get_or_create(
            name=gname, defaults={"leader": candidates[0], "village": v}
        )
        groups.append(grp)
        member_target = candidates[:20] if gname == "Sanwer Sarpanch Group" else candidates[:10]
        GroupMember.objects.bulk_create(
            [GroupMember(group=grp, farmer=m) for m in member_target], ignore_conflicts=True
        )
        GroupRate.objects.get_or_create(
            group=grp,
            service_type=services["SEED_DRILL"],
            valid_from=today - timedelta(days=90),
            defaults={"rate": seed_rate},
        )
    return farmers, fields_by_farmer, groups


@transaction.atomic
def seed_history(
    *,
    owner: User,
    mechanic: User,
    farmers: list[Farmer],
    fields_by_farmer: dict[str, list[Field]],
    services: dict[str, ServiceType],
    job_count: int,
) -> dict[str, int]:
    if Invoice.objects.count() >= job_count:
        return {"historical_jobs": 0}

    rng = random.Random(SEED + 20)  # noqa: S311
    today = timezone.localdate()
    tractors = list(
        Machine.objects.filter(kind="POWER_UNIT", machine_type="TRACTOR")
        .exclude(asset_code="TRC-08")  # TRC-08 intentionally idle for Owner Day scenario
        .order_by("asset_code")
    )
    rotavators = list(Machine.objects.filter(machine_type="ROTAVATOR").order_by("asset_code"))
    drills = list(Machine.objects.filter(machine_type="SEED_DRILL").order_by("asset_code"))
    combines = list(Machine.objects.filter(machine_type="COMBINE").order_by("asset_code"))
    operators = list(Operator.objects.order_by("id"))

    # Spare parts incl. Combine Belt qty 0 (scenario 4) and low-stock items
    parts_data = [
        ("Combine Drive Belt", "CMB-BLT-01", 0, 2, Decimal("3200.00")),
        ("Rotavator Blade Set", "ROT-BLD-01", 3, 5, Decimal("1800.00")),
        ("Diesel Filter Element", "DSL-FLT-01", 12, 4, Decimal("450.00")),
        ("Engine Oil 15W40 (5L)", "OIL-15W-05", 2, 6, Decimal("1450.00")),
        ("Hydraulic Hose Kit", "HYD-HSE-01", 1, 3, Decimal("2100.00")),
        ("Seed Drill Tube", "SD-TUB-01", 18, 6, Decimal("320.00")),
    ]
    for pname, pno, qty, reorder, cost in parts_data:
        SparePart.objects.get_or_create(
            part_no=pno,
            defaults={
                "name": pname,
                "qty_on_hand": qty,
                "reorder_level": reorder,
                "unit_cost": cost,
            },
        )

    # Historical completed jobs spread over the last 75 days (mostly PAID, some PARTIAL/UNPAID)
    svc_choices = [
        services["TRACTOR_ROTAVATOR"],
        services["SEED_DRILL"],
        services["COMBINE"],
    ]
    svc_weights = [0.5, 0.35, 0.15]

    inv_seq = Invoice.objects.count() + 1
    created_jobs = 0
    for idx in range(job_count):
        days_ago = rng.randint(1, 75)
        work_day = today - timedelta(days=days_ago)
        farmer = farmers[idx % len(farmers)]
        fields = fields_by_farmer.get(str(farmer.id))
        if not fields:
            continue
        field = fields[0]
        svc = rng.choices(svc_choices, weights=svc_weights, k=1)[0]
        hours = round(rng.uniform(1.5, 5.0), 2)
        start_dt = _ist(work_day, rng.choice([6, 9, 12, 14]), 0)
        end_dt = start_dt + timedelta(hours=hours)
        pad = timedelta(minutes=30)

        if svc.code == "COMBINE":
            machine = rng.choice(combines)
            implement = None
            unit_qty = field.area_acres
            amount = quantize_money(unit_qty * svc.base_rate)
            unit_label = "ACRE"
        elif svc.code == "SEED_DRILL":
            machine = rng.choice(tractors)
            implement = rng.choice(drills)
            unit_qty = field.area_acres
            amount = quantize_money(unit_qty * svc.base_rate)
            unit_label = "ACRE"
        else:
            machine = rng.choice(tractors)
            implement = rng.choice(rotavators)
            bill_hours = Decimal(str(max(1.0, round(hours * 4) / 4))).quantize(Decimal("0.01"))
            unit_qty = bill_hours
            amount = quantize_money(bill_hours * svc.base_rate)
            unit_label = "HOUR"

        op = rng.choice(operators)
        booking = Booking.objects.create(
            farmer=farmer,
            field=field,
            service_type=svc,
            crop="WHEAT" if svc.code == "SEED_DRILL" else None,
            window_start=start_dt,
            window_end=end_dt,
            est_acres=field.area_acres,
            est_hours=Decimal(str(hours)),
            source="CALL",
            status=Booking.Status.COMPLETED,
            created_by=owner,
        )
        # Historical DONE assignments bypass active overlap exclusions
        assignment = Assignment.objects.create(
            booking=booking,
            machine=machine,
            implement=implement,
            operator=op,
            work_period=_rng(start_dt, end_dt),
            blocked_period=_rng(start_dt - pad, end_dt + pad),
            status=Assignment.Status.DONE,
            created_by=owner,
        )
        base_meter = Decimal(str(800 + idx * 2))
        end_meter = (base_meter + Decimal(str(hours))).quantize(Decimal("0.01"))
        job = Job.objects.create(
            assignment=assignment,
            client_uuid=uuid.uuid5(uuid.NAMESPACE_DNS, f"dharti-hist-job-{idx}"),
            status=Job.Status.BILLED,
            started_at=start_dt,
            ended_at=end_dt,
            start_hour_meter=base_meter,
            end_hour_meter=end_meter,
            claimed_area_acres=field.area_acres,
            recorded_area_acres=field.area_acres,
            final_area_acres=field.area_acres,
            area_method=Job.AreaMethod.OPERATOR_ESTIMATE,
            confirmed_by_farmer_at=end_dt,
            confirm_method=Job.ConfirmMethod.ON_SCREEN,
            start_meter_photo=_gen_sample_photo(f"Start_{machine.asset_code}", idx * 2)
            if idx % 3 == 0
            else None,
            finish_photo=_gen_sample_photo(f"Finish_{machine.asset_code}", idx * 2 + 1)
            if idx % 3 == 0
            else None,
        )
        OperatorTimeEntry.objects.create(
            operator=op,
            job=job,
            hours=Decimal(str(max(1.0, round(hours * 4) / 4))).quantize(Decimal("0.01")),
            rate=op.hourly_wage,
            amount=quantize_money(Decimal(str(max(1.0, round(hours * 4) / 4))) * op.hourly_wage),
            pay_period=work_day.strftime("%Y-%m"),
        )

        # Fuel log on ~40% of jobs (normal consumption ~3.2 L/h)
        if rng.random() < 0.4:
            litres = Decimal(str(round(hours * rng.uniform(2.8, 3.6), 2)))
            FuelLog.objects.create(
                machine=machine,
                job=job,
                litres=litres,
                cost=quantize_money(litres * Decimal("95.00")),
                hour_meter_at_fill=end_meter,
                filled_by=owner,
                filled_at=end_dt,
            )

        # Invoice + lines + DUES ledger
        roll = rng.random()
        if roll < 0.60:
            inv_status = Invoice.Status.PAID
            paid_amt = amount
        elif roll < 0.85:
            inv_status = Invoice.Status.PARTIAL
            paid_amt = quantize_money(amount * Decimal("0.5"))
        else:
            inv_status = Invoice.Status.UNPAID
            paid_amt = Decimal("0.00")

        issue_date = work_day
        invoice = Invoice.objects.create(
            invoice_no=f"DAR-{issue_date.year}-{inv_seq:06d}",
            farmer=farmer,
            job=job,
            issue_date=issue_date,
            due_date=issue_date + timedelta(days=30),
            total=amount,
            status=inv_status,
        )
        inv_seq += 1
        InvoiceLine.objects.create(
            invoice=invoice,
            description=f"{svc.name} ({unit_qty} {unit_label})",
            quantity=unit_qty,
            unit=unit_label,
            rate=svc.base_rate,
            amount=amount,
        )
        LedgerEntry.objects.create(
            farmer=farmer,
            account=LedgerAccount.DUES,
            entry_type=LedgerEntryType.INVOICE,
            amount=amount,
            ref_type="Invoice",
            ref_id=invoice.invoice_no,
            created_by=owner,
        )
        if paid_amt > 0:
            method = "UPI" if rng.random() < 0.55 else "CASH"
            pay = Payment.objects.create(
                invoice=invoice,
                amount=paid_amt,
                method=method,
                reference=f"UPI-{inv_seq:06d}" if method == "UPI" else "",
                paid_at=end_dt,
                received_by=owner,
                idempotency_key=uuid.uuid5(uuid.NAMESPACE_DNS, f"dharti-hist-pay-{idx}"),
            )
            LedgerEntry.objects.create(
                farmer=farmer,
                account=LedgerAccount.DUES,
                entry_type=LedgerEntryType.PAYMENT,
                amount=-paid_amt,
                ref_type="Payment",
                ref_id=str(pay.pk),
                created_by=owner,
            )
        created_jobs += 1

    # Advance invoice_no_seq past seeded invoices so new invoices never collide!
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT setval('invoice_no_seq', %s, true)", [max(1, inv_seq)])

    # Loss-making machine: TRC-07 heavy service + fuel cost
    trc7 = Machine.objects.filter(asset_code="TRC-07").first()
    if trc7:
        ServiceRecord.objects.create(
            machine=trc7,
            kind=ServiceRecord.Kind.REPAIR,
            done_at_hours=trc7.engine_hours,
            done_on=today - timedelta(days=5),
            cost=Decimal("42000.00"),
            notes="Major clutch & gearbox overhaul",
            mechanic=mechanic,
        )
        FuelLog.objects.create(
            machine=trc7,
            job=None,
            litres=Decimal("85.00"),
            cost=Decimal("8075.00"),
            hour_meter_at_fill=trc7.engine_hours + Decimal("2.00"),
            filled_by=owner,
            filled_at=_ist(today - timedelta(days=2), 18, 0),
        )

    # Normal periodic service record for TRC-01
    trc1 = Machine.objects.filter(asset_code="TRC-01").first()
    if trc1:
        ServiceRecord.objects.create(
            machine=trc1,
            kind=ServiceRecord.Kind.SCHEDULED,
            done_at_hours=trc1.last_service_hours,
            done_on=today - timedelta(days=20),
            cost=Decimal("4800.00"),
            notes="250h oil, filter & greasing service",
            mechanic=mechanic,
        )

    return {"historical_jobs": created_jobs}


@transaction.atomic
def seed_scenarios(
    *,
    owner: User,
    manager: User,
    mechanic: User,
    farmers: list[Farmer],
    fields_by_farmer: dict[str, list[Field]],
    services: dict[str, ServiceType],
    groups: list[FarmerGroup],
) -> None:
    """Create the 6 named demo scenarios idempotently."""
    today = timezone.localdate()
    tomorrow = today + timedelta(days=1)
    now = timezone.now()

    # Scenario 1: 2 operators on leave tomorrow (Rain week)
    ops = list(Operator.objects.order_by("id"))
    if len(ops) >= 10:
        for op in ops[8:10]:
            if not OperatorUnavailability.objects.filter(operator=op).exists():
                OperatorUnavailability.objects.create(
                    operator=op,
                    period=_rng(_ist(tomorrow, 6, 0), _ist(tomorrow + timedelta(days=1), 19, 0)),
                    reason="Gone to sow own fields",
                )

    # Scenario 2: Black soil job for Operator 1 (9876500101 / Ravi Verma) TODAY
    if not Booking.objects.filter(notes__contains="[DEMO:BLACK_SOIL]").exists():
        f_black = farmers[0]
        field_black = Field.objects.create(
            farmer=f_black,
            village=f_black.village,
            label="Black Soil Plot (12 bigha)",
            area_acres=Decimal("3.00"),
            entered_value=Decimal("12.00"),
            entered_unit=FromUnit.BIGHA,
            factor_used=Decimal("0.250000"),
        )
        trc1 = Machine.objects.get(asset_code="TRC-01")
        rot1 = Machine.objects.get(asset_code="ROT-01")
        op1 = Operator.objects.get(user__phone="9876500101")
        b_start = _ist(today, 6, 0)
        b_end = _ist(today, 9, 0)
        bk = Booking.objects.create(
            farmer=f_black,
            field=field_black,
            service_type=services["TRACTOR_ROTAVATOR"],
            window_start=b_start,
            window_end=b_end,
            est_acres=Decimal("3.00"),
            est_hours=Decimal("3.00"),
            source="CALL",
            status=Booking.Status.CONFIRMED,
            notes="[DEMO:BLACK_SOIL] 12 bigha claimed -> 3.00 ac",
            created_by=manager,
        )
        Assignment.objects.create(
            booking=bk,
            machine=trc1,
            implement=rot1,
            operator=op1,
            work_period=_rng(b_start, b_end),
            blocked_period=_rng(b_start - timedelta(minutes=30), b_end + timedelta(minutes=30)),
            status=Assignment.Status.CONFIRMED,
            created_by=manager,
        )

    # Scenario 1b: Rain week SEED_DRILL competing bookings for tomorrow
    if not Booking.objects.filter(notes__contains="[DEMO:RAIN_WEEK]").exists():
        sarpanch_grp = next(
            (g for g in groups if "Sarpanch" in g.name), groups[0] if groups else None
        )
        for i in range(8):
            fm = farmers[(i + 1) % len(farmers)]
            flds = fields_by_farmer.get(str(fm.id))
            if not flds:
                continue
            slot_h = 6 + (i % 4) * 3
            ws = _ist(tomorrow, slot_h, 0)
            we = ws + timedelta(hours=2)
            Booking.objects.create(
                farmer=fm,
                field=flds[0],
                service_type=services["SEED_DRILL"],
                group=sarpanch_grp if i < 2 else None,
                crop="SOYBEAN",
                window_start=ws,
                window_end=we,
                est_acres=flds[0].area_acres,
                est_hours=Decimal("2.00"),
                source="WHATSAPP",
                status=Booking.Status.WAITLISTED if i >= 5 else Booking.Status.REQUESTED,
                notes=f"[DEMO:RAIN_WEEK] #{i + 1} competing seed drill request",
                created_by=manager,
            )
        try:
            run_allocator(service_type=services["SEED_DRILL"], from_date=tomorrow, actor=manager)
        except Exception:  # noqa: S110 - best effort during seed
            pass

    # Scenario 3: Overdue tools (PMP-001 7 days overdue, SPR-001 3 days overdue)
    if not ToolCheckout.objects.exists():
        pmp1 = ToolItem.objects.get(asset_code="PMP-001")
        spr1 = ToolItem.objects.get(asset_code="SPR-001")
        ToolCheckout.objects.create(
            tool=pmp1,
            farmer=farmers[1],
            out_at=now - timedelta(days=10),
            due_at=now - timedelta(days=7),
            out_condition=Condition.GOOD,
            deposit_held=Decimal("1000.00"),
            checked_out_by=manager,
        )
        pmp1.status = ToolItem.Status.CHECKED_OUT
        pmp1.save(update_fields=["status"])

        ToolCheckout.objects.create(
            tool=spr1,
            farmer=farmers[2],
            out_at=now - timedelta(days=5),
            due_at=now - timedelta(days=3),
            out_condition=Condition.GOOD,
            deposit_held=Decimal("1000.00"),
            checked_out_by=manager,
        )
        spr1.status = ToolItem.Status.CHECKED_OUT
        spr1.save(update_fields=["status"])

    # Scenario 4: CMB-01 service hard stop + open breakdown
    cmb1 = Machine.objects.filter(asset_code="CMB-01").first()
    if (
        cmb1
        and not Breakdown.objects.filter(machine=cmb1, status__in=["OPEN", "PART_WAITING"]).exists()
    ):
        cmb1.engine_hours = (
            cmb1.last_service_hours + cmb1.service_interval_hours + Decimal("110.00")
        )
        cmb1.status = Machine.Status.OUT_OF_SERVICE
        cmb1.save(update_fields=["engine_hours", "status"])
        belt = SparePart.objects.filter(part_no="CMB-BLT-01").first()
        Breakdown.objects.create(
            machine=cmb1,
            reported_by=mechanic,
            reported_at=now - timedelta(hours=6),
            description="Main drive belt snapped mid-harvest; awaiting replacement stock",
            required_part=belt,
            status=Breakdown.Status.PART_WAITING,
        )

    # Scenario 5: Missed-call & WhatsApp voice intake items
    if not IntakeRequest.objects.exists():
        intake_notes = [
            ("MISSED_CALL", "9826011101", "Need rotavator in Sanwer tomorrow morning (2 bigha)"),
            ("CALL", "9826011102", "Seed drill enquiry for soybean, Betma road plot"),
            ("MISSED_CALL", "9826011103", "Call back for battery sprayer rental"),
            ("CALL", "9826011104", "Combine harvester slot for wheat next week"),
            ("MISSED_CALL", "9826011105", "Confirm diesel charges and pending khata balance"),
            ("WHATSAPP_VOICE", "9826011106", "Voice note: 12 bigha rotavator needed urgently"),
        ]
        for ch, ph, note in intake_notes:
            IntakeRequest.objects.create(
                channel=ch,
                phone=ph,
                note=note,
                audio_ref="voice-demo-01.ogg" if ch == "WHATSAPP_VOICE" else "",
                status=IntakeRequest.Status.OPEN,
                handled_by=manager if ch == "CALL" else None,
            )

    # Scenario 6: Hindi Outbox messages (PENDING, SENT, DEAD)
    if not Outbox.objects.exists():
        enqueue(
            "BOOKING_CONFIRMED",
            farmer=farmers[0],
            payload={
                "farmer_name": farmers[0].name,
                "token_no": 1,
                "service_name": "ट्रैक्टर + रोटावेटर",
                "date": today.strftime("%d-%m-%Y"),
                "time": "06:00 AM",
                "operator_name": "Ravi Verma",
                "operator_phone": "9876500101",
            },
            dedupe_key="seed:confirmed:1",
        )
        sent = enqueue(
            "BILL",
            farmer=farmers[1],
            payload={
                "farmer_name": farmers[1].name,
                "invoice_no": "DAR-2026-000001",
                "date": today.strftime("%d-%m-%Y"),
                "service_name": "सीड ड्रिल",
                "qty_text": "3.00 एकड़",
                "rate": "900.00",
                "total": "2700.00",
                "balance_due": "1200.00",
                "due_date": (today + timedelta(days=30)).strftime("%d-%m-%Y"),
            },
            dedupe_key="seed:bill:1",
        )
        Outbox.objects.filter(pk=sent.pk).update(status=Outbox.Status.SENT, sent_at=now)
        dead = enqueue(
            "REMINDER_1",
            farmer=farmers[2],
            payload={
                "farmer_name": farmers[2].name,
                "invoice_no": "DAR-2026-000005",
                "due_date": (today - timedelta(days=5)).strftime("%d-%m-%Y"),
                "balance_due": "1800.00",
            },
            dedupe_key="seed:dead:1",
        )
        Outbox.objects.filter(pk=dead.pk).update(status=Outbox.Status.DEAD, attempts=5)

    # Scenario 7: Tractor Loan EMIs & 40% Harvester Subsidy Claim (PS p.5)
    if not Loan.objects.exists():
        trc1 = Machine.objects.filter(asset_code="TRC-01").first()
        trc2 = Machine.objects.filter(asset_code="TRC-02").first()
        cmb2 = Machine.objects.filter(asset_code="CMB-02").first()
        if trc1:
            Loan.objects.create(
                machine=trc1,
                emi_amount=Decimal("14500.00"),
                due_day=5,
                remaining_emis=18,
            )
        if trc2:
            Loan.objects.create(
                machine=trc2,
                emi_amount=Decimal("15200.00"),
                due_day=10,
                remaining_emis=12,
            )
        if cmb2:
            Loan.objects.create(
                machine=cmb2,
                emi_amount=Decimal("38500.00"),
                due_day=15,
                remaining_emis=24,
            )
    if not SubsidyClaim.objects.exists():
        cmb2 = Machine.objects.filter(asset_code="CMB-02").first()
        if cmb2:
            SubsidyClaim.objects.create(
                machine=cmb2,
                scheme="SMAM Combine Harvester Subsidy (MP)",
                percent=Decimal("40.00"),
                eligible_cost=Decimal("2200000.00"),
                claim_amount=Decimal("880000.00"),
                cap_note="40% indicative claim; subject to MP state/scheme cap",
                status="FILED",
                filed_on=today - timedelta(days=25),
            )

    # Scenario 8: One live DISPUTED job (PS p.4: 12 bigha claimed vs 3.80 ac recorded)
    if not Job.objects.filter(status=Job.Status.DISPUTED).exists():
        disputed_farmer = farmers[3]
        df_fields = fields_by_farmer.get(str(disputed_farmer.id))
        if df_fields:
            trc3 = Machine.objects.get(asset_code="TRC-03")
            rot3 = Machine.objects.get(asset_code="ROT-03")
            op3 = Operator.objects.order_by("id")[2]
            d_start = _ist(today - timedelta(days=1), 7, 0)
            d_end = _ist(today - timedelta(days=1), 11, 0)
            dbk = Booking.objects.create(
                farmer=disputed_farmer,
                field=df_fields[0],
                service_type=services["TRACTOR_ROTAVATOR"],
                window_start=d_start,
                window_end=d_end,
                est_acres=Decimal("3.00"),
                est_hours=Decimal("3.00"),
                source="CALL",
                status=Booking.Status.COMPLETED,
                notes="[DEMO:DISPUTE] Claimed 12 bigha, wet black soil",
                created_by=manager,
            )
            dasgn = Assignment.objects.create(
                booking=dbk,
                machine=trc3,
                implement=rot3,
                operator=op3,
                work_period=_rng(d_start, d_end),
                blocked_period=_rng(d_start - timedelta(minutes=30), d_end + timedelta(minutes=30)),
                status=Assignment.Status.DONE,
                created_by=manager,
            )
            Job.objects.create(
                assignment=dasgn,
                client_uuid=uuid.uuid5(uuid.NAMESPACE_DNS, "dharti-demo-disputed-job"),
                status=Job.Status.DISPUTED,
                started_at=d_start,
                ended_at=d_end,
                start_hour_meter=Decimal("1200.00"),
                end_hour_meter=Decimal("1204.00"),
                claimed_area_acres=Decimal("3.00"),
                recorded_area_acres=Decimal("3.85"),
                area_method=Job.AreaMethod.OPERATOR_ESTIMATE,
                discrepancy_flag=True,
                dispute_note="Farmer says field is 12 bigha (3.0 ac); stuck in black soil",
                start_meter_photo=_gen_sample_photo("Disputed_Start_TRC05", 9001),
                finish_photo=_gen_sample_photo("Disputed_Finish_TRC05", 9002),
            )
