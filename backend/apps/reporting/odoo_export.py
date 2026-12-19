"""F4 Odoo-importable CSV exports (read-only; gated by FEATURE_ODOO_EXPORT).

Column headers follow standard Odoo 17/18 import templates for ``res.partner`` (contacts) and
``account.move`` (customer invoices). NOTE: Not yet verified against a live Odoo instance —
run a test import in Odoo before claiming full compatibility.
"""

from __future__ import annotations

import csv
import io

from apps.billing.models import Invoice
from apps.farmers.models import Farmer

CONTACTS_HEADERS = [
    "id",
    "name",
    "phone",
    "mobile",
    "city",
    "state_id",
    "country_id",
    "customer_rank",
    "company_type",
    "lang",
    "comment",
]

INVOICES_HEADERS = [
    "id",
    "name",
    "move_type",
    "partner_id/id",
    "invoice_date",
    "invoice_date_due",
    "currency_id",
    "invoice_line_ids/name",
    "invoice_line_ids/quantity",
    "invoice_line_ids/price_unit",
    "invoice_line_ids/tax_ids",
]


def _csv_string(headers: list[str], rows: list[list[object]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue()


def export_contacts_csv() -> str:
    farmers = Farmer.objects.select_related("village").order_by("id")
    rows = [
        [
            f"dharti_farmer_{f.pk}",
            f.name,
            f"+91{f.phone}",
            f"+91{f.phone}",
            f.village.name if f.village_id else "",
            "Madhya Pradesh",
            "India",
            1,
            "person",
            "hi_IN" if f.language == "hi" else "en_IN",
            f"Village: {f.village.name} ({f.village.district})" if f.village_id else "",
        ]
        for f in farmers
    ]
    return _csv_string(CONTACTS_HEADERS, rows)


def export_invoices_csv() -> str:
    invoices = (
        Invoice.objects.select_related("farmer")
        .prefetch_related("lines")
        .exclude(status=Invoice.Status.VOID)
        .order_by("issue_date", "id")
    )
    rows: list[list[object]] = []
    for inv in invoices:
        lines = list(inv.lines.all())
        if not lines:
            continue
        for idx, line in enumerate(lines):
            # Odoo multi-line invoice import format: populate header columns on first line only.
            rows.append(
                [
                    f"dharti_inv_{inv.pk}" if idx == 0 else "",
                    inv.invoice_no if idx == 0 else "",
                    "out_invoice" if idx == 0 else "",
                    f"dharti_farmer_{inv.farmer_id}" if idx == 0 else "",
                    inv.issue_date.isoformat() if idx == 0 else "",
                    inv.due_date.isoformat() if idx == 0 else "",
                    "INR" if idx == 0 else "",
                    line.description,
                    str(line.quantity),
                    str(line.rate),
                    "",  # SAC 9986 agricultural hire: no GST line
                ]
            )
    return _csv_string(INVOICES_HEADERS, rows)
