"""Reporting read side: ranges over the real SQL views, dashboard, machines, dues, CSV.

Views are period-agnostic; daily helper views (`v_machine_pnl_daily`, `v_daily_machine_work`,
`v_implement_usage_daily`) are summed for today/week/season ranges here. Everything is one
constant set of SQL queries (no per-machine N+1).
"""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from decimal import Decimal

from apps.common.errors import ValidationFailed
from apps.common.money import quantize_money
from django.db import connection
from django.utils import timezone

RANGES = ("today", "week", "season")
EXPORT_METRICS = (
    "machine_pnl",
    "implement_usage",
    "utilization",
    "dues",
    "fuel_anomalies",
    "alerts",
)


def _rows(cursor) -> list[dict]:
    columns = [col.name for col in cursor.description]
    return [dict(zip(columns, row, strict=False)) for row in cursor.fetchall()]


def _money(value) -> str:
    return str(quantize_money(value if value is not None else Decimal("0.00")))


def _pct(numerator, denominator) -> str:
    if not denominator or Decimal(str(denominator)) <= 0:
        return "0.00"
    value = (Decimal(str(numerator)) / Decimal(str(denominator)) * Decimal("100")).quantize(
        Decimal("0.01")
    )
    return str(value)


# --------------------------------------------------------------------------- ranges


def resolve_range(range_key: str | None = None, today: date | None = None) -> dict:
    """Resolve `today | week | season` to inclusive IST date bounds."""
    from apps.accounts.selectors import get_setting

    key = (range_key or "today").strip().lower()
    if key not in RANGES:
        raise ValidationFailed(fields={"range": ["Use range=today, week or season."]})
    today = today or timezone.localdate()
    if key == "today":
        start = end = today
    elif key == "week":
        start = today - timedelta(days=today.weekday())
        end = today
    else:
        starts = get_setting("DASHBOARD_SEASON_START") or {}
        candidates: list[date] = []
        for value in starts.values():
            try:
                month, day = (int(part) for part in str(value).split("-", 1))
            except (ValueError, AttributeError):
                continue
            for year in (today.year, today.year - 1):
                try:
                    candidate = date(year, month, day)
                except ValueError:
                    continue
                if candidate <= today:
                    candidates.append(candidate)
        start = max(candidates) if candidates else date(today.year, 1, 1)
        if start > today:
            start = date(today.year, 1, 1)
        end = today
    return {"range": key, "from_date": start, "to_date": end}


# --------------------------------------------------------------------------- queries


def _machine_rows(start: date, end: date) -> list[dict]:
    sql = """
        SELECT
            m.id AS machine_id,
            m.asset_code,
            m.machine_type,
            m.status,
            COALESCE(p.income, 0) AS income,
            COALESCE(p.fuel_cost, 0) AS fuel_cost,
            COALESCE(p.service_cost, 0) AS service_cost,
            COALESCE(p.parts_cost, 0) AS parts_cost,
            COALESCE(p.wages_cost, 0) AS wages_cost,
            COALESCE(p.emi_cost, 0) AS emi_cost,
            COALESCE(p.cost, 0) AS cost,
            COALESCE(p.profit, 0) AS profit,
            COALESCE(u.worked_hours, 0) AS worked_hours,
            COALESCE(u.available_hours, 0) AS available_hours
        FROM catalog_machine m
        LEFT JOIN (
            SELECT machine_id,
                   SUM(income) AS income,
                   SUM(fuel_cost) AS fuel_cost,
                   SUM(service_cost) AS service_cost,
                   SUM(parts_cost) AS parts_cost,
                   SUM(wages_cost) AS wages_cost,
                   SUM(emi_cost) AS emi_cost,
                   SUM(cost) AS cost,
                   SUM(profit) AS profit
            FROM v_machine_pnl_daily
            WHERE day BETWEEN %s AND %s
            GROUP BY machine_id
        ) p ON p.machine_id = m.id
        LEFT JOIN (
            SELECT machine_id,
                   SUM(worked_hours) AS worked_hours,
                   SUM(available_hours) AS available_hours
            FROM v_daily_machine_work
            WHERE day BETWEEN %s AND %s
            GROUP BY machine_id
        ) u ON u.machine_id = m.id
        WHERE m.kind IN ('POWER_UNIT', 'SELF_PROPELLED')
        ORDER BY m.asset_code
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [start, end, start, end])
        rows = _rows(cursor)
    out = []
    for row in rows:
        worked = row["worked_hours"]
        available = row["available_hours"]
        out.append(
            {
                "machine_id": row["machine_id"],
                "asset_code": row["asset_code"],
                "machine_type": row["machine_type"],
                "status": row["status"],
                "income": _money(row["income"]),
                "cost": _money(row["cost"]),
                "profit": _money(row["profit"]),
                "fuel_cost": _money(row["fuel_cost"]),
                "service_cost": _money(row["service_cost"]),
                "parts_cost": _money(row["parts_cost"]),
                "wages_cost": _money(row["wages_cost"]),
                "emi_cost": _money(row["emi_cost"]),
                "worked_hours": _money(worked),
                "available_hours": _money(available),
                "utilization_pct": _pct(worked, available),
                "is_idle": Decimal(str(worked or 0)) <= 0,
            }
        )
    return out


def _implement_rows(start: date, end: date) -> list[dict]:
    sql = """
        SELECT
            m.id AS machine_id,
            m.asset_code,
            m.machine_type,
            COALESCE(SUM(d.jobs), 0)::bigint AS jobs,
            COALESCE(SUM(d.hours), 0) AS hours,
            COALESCE(SUM(d.acres), 0) AS acres
        FROM catalog_machine m
        LEFT JOIN v_implement_usage_daily d
            ON d.machine_id = m.id AND d.day BETWEEN %s AND %s
        WHERE m.kind = 'IMPLEMENT'
        GROUP BY m.id, m.asset_code, m.machine_type
        ORDER BY m.asset_code
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [start, end])
        rows = _rows(cursor)
    return [
        {
            "machine_id": row["machine_id"],
            "asset_code": row["asset_code"],
            "machine_type": row["machine_type"],
            "jobs": int(row["jobs"]),
            "hours": _money(row["hours"]),
            "acres": _money(row["acres"]),
        }
        for row in rows
    ]


def dues_report() -> dict:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT village_id, village, bucket_0_30, bucket_31_60, bucket_60_plus, total
            FROM v_dues_by_village
            ORDER BY total DESC, village
            """
        )
        rows = _rows(cursor)
    results = []
    totals = {
        "bucket_0_30": Decimal("0.00"),
        "bucket_31_60": Decimal("0.00"),
        "bucket_60_plus": Decimal("0.00"),
        "total": Decimal("0.00"),
    }
    for row in rows:
        bucket_names = ("bucket_0_30", "bucket_31_60", "bucket_60_plus", "total")
        for key in bucket_names:
            totals[key] = quantize_money(totals[key] + Decimal(str(row[key] or 0)))
        results.append(
            {
                "village_id": row["village_id"],
                "village": row["village"],
                "bucket_0_30": _money(row["bucket_0_30"]),
                "bucket_31_60": _money(row["bucket_31_60"]),
                "bucket_60_plus": _money(row["bucket_60_plus"]),
                "total": _money(row["total"]),
            }
        )
    return {
        "as_of": timezone.localdate().isoformat(),
        "results": results,
        "totals": {key: _money(totals[key]) for key in totals},
    }


def fuel_anomalies_report(*, flagged_only: bool = True) -> list[dict]:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT fuel_log_id, machine_id, asset_code, filled_at, litres,
                   hours_since_prev_fill, litres_per_hour, flag_no_job,
                   flag_high_consumption
            FROM v_fuel_anomalies
            ORDER BY filled_at DESC NULLS LAST, fuel_log_id DESC
            """
        )
        rows = _rows(cursor)
    out = []
    for row in rows:
        if flagged_only and not (row["flag_no_job"] or row["flag_high_consumption"]):
            continue
        out.append(
            {
                "fuel_log_id": row["fuel_log_id"],
                "machine_id": row["machine_id"],
                "asset_code": row["asset_code"],
                "filled_at": row["filled_at"].isoformat() if row["filled_at"] else None,
                "litres": _money(row["litres"]),
                "hours_since_prev_fill": _money(row["hours_since_prev_fill"])
                if row["hours_since_prev_fill"] is not None
                else None,
                "litres_per_hour": _money(row["litres_per_hour"])
                if row["litres_per_hour"] is not None
                else None,
                "flag_no_job": bool(row["flag_no_job"]),
                "flag_high_consumption": bool(row["flag_high_consumption"]),
            }
        )
    return out


def alerts_report(kind: str | None = None) -> list[dict]:
    sql = """
        SELECT kind, severity, entity, entity_id, message
        FROM v_alerts
        {where}
        ORDER BY CASE severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1
                 WHEN 'WARNING' THEN 2 ELSE 3 END, kind, entity_id
    """
    params: list = []
    where = ""
    if kind:
        where = "WHERE kind = %s"
        params.append(kind)
    with connection.cursor() as cursor:
        cursor.execute(sql.format(where=where), params)  # noqa: S608 - fixed SQL template
        return _rows(cursor)


def _operational_counts() -> dict:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT
              (SELECT COUNT(*) FROM operations_job
               WHERE status IN ('STARTED', 'AWAITING_CONFIRMATION')) AS active_jobs,
              (SELECT COUNT(*) FROM notifications_outbox
               WHERE status = 'PENDING') AS pending_outbox,
              (SELECT COUNT(*) FROM tools_toolcheckout
               WHERE in_at IS NULL AND due_at < NOW()) AS overdue_tools
            """
        )
        row = cursor.fetchone()
    return {
        "active_jobs": int(row[0]),
        "pending_outbox": int(row[1]),
        "overdue_tools": int(row[2]),
    }


# --------------------------------------------------------------------------- composed reports


def machine_report(range_key: str | None = None, today: date | None = None) -> dict:
    bounds = resolve_range(range_key, today)
    machines = _machine_rows(bounds["from_date"], bounds["to_date"])
    implements = _implement_rows(bounds["from_date"], bounds["to_date"])
    return {
        "range": bounds["range"],
        "from_date": bounds["from_date"].isoformat(),
        "to_date": bounds["to_date"].isoformat(),
        "machines": machines,
        "implements": implements,
    }


def dashboard(range_key: str | None = None, today: date | None = None) -> dict:
    bounds = resolve_range(range_key, today)
    start, end = bounds["from_date"], bounds["to_date"]
    machines = _machine_rows(start, end)
    implements = _implement_rows(start, end)
    dues = dues_report()
    anomalies = fuel_anomalies_report(flagged_only=True)
    alerts = alerts_report()
    counts = _operational_counts()
    income_total = quantize_money(sum((Decimal(m["income"]) for m in machines), Decimal("0.00")))
    cost_total = quantize_money(sum((Decimal(m["cost"]) for m in machines), Decimal("0.00")))
    profit_total = quantize_money(income_total - cost_total)
    idle_machines = [m["asset_code"] for m in machines if m["is_idle"]]
    loss_making = [m["asset_code"] for m in machines if Decimal(m["profit"]) < 0]
    return {
        "range": bounds["range"],
        "from_date": start.isoformat(),
        "to_date": end.isoformat(),
        "totals": {
            "income": str(income_total),
            "cost": str(cost_total),
            "profit": str(profit_total),
            "dues": dues["totals"]["total"],
        },
        "machines": machines,
        "idle_machines": idle_machines,
        "loss_making_machines": loss_making,
        "implements": implements,
        "dues": dues,
        "fuel_anomalies": anomalies,
        "alerts": alerts,
        "counts": counts,
    }


def dues_api() -> dict:
    return dues_report()


# --------------------------------------------------------------------------- CSV export


def _csv_bytes(headers: list[str], rows: list[list]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def export_csv(metric: str, range_key: str | None = None, today: date | None = None) -> dict:
    metric = (metric or "").strip().lower()
    if metric not in EXPORT_METRICS:
        raise ValidationFailed(fields={"metric": [f"Use metric={', '.join(EXPORT_METRICS)}."]})
    bounds = (
        resolve_range(range_key, today)
        if metric
        in {
            "machine_pnl",
            "implement_usage",
            "utilization",
        }
        else {
            "range": range_key or "today",
            "from_date": today or timezone.localdate(),
            "to_date": today or timezone.localdate(),
        }
    )
    start, end = bounds["from_date"], bounds["to_date"]
    if metric == "machine_pnl":
        rows = _machine_rows(start, end)
        headers = [
            "machine_id",
            "asset_code",
            "machine_type",
            "income",
            "fuel_cost",
            "service_cost",
            "parts_cost",
            "wages_cost",
            "emi_cost",
            "cost",
            "profit",
            "worked_hours",
            "available_hours",
            "utilization_pct",
            "is_idle",
        ]
        data = [[row[key] for key in headers] for row in rows]
    elif metric == "utilization":
        rows = _machine_rows(start, end)
        headers = [
            "machine_id",
            "asset_code",
            "worked_hours",
            "available_hours",
            "utilization_pct",
        ]
        data = [[row[key] for key in headers] for row in rows]
    elif metric == "implement_usage":
        rows = _implement_rows(start, end)
        headers = ["machine_id", "asset_code", "machine_type", "jobs", "hours", "acres"]
        data = [[row[key] for key in headers] for row in rows]
    elif metric == "dues":
        rows = dues_report()["results"]
        headers = [
            "village_id",
            "village",
            "bucket_0_30",
            "bucket_31_60",
            "bucket_60_plus",
            "total",
        ]
        data = [[row[key] for key in headers] for row in rows]
    elif metric == "fuel_anomalies":
        rows = fuel_anomalies_report(flagged_only=True)
        headers = [
            "fuel_log_id",
            "machine_id",
            "asset_code",
            "filled_at",
            "litres",
            "hours_since_prev_fill",
            "litres_per_hour",
            "flag_no_job",
            "flag_high_consumption",
        ]
        data = [[row[key] for key in headers] for row in rows]
    else:
        rows = alerts_report()
        headers = ["kind", "severity", "entity", "entity_id", "message"]
        data = [[row[key] for key in headers] for row in rows]
    filename = f"{metric}-{bounds['range']}-{start.isoformat()}-to-{end.isoformat()}.csv"
    return {
        "filename": filename,
        "content": _csv_bytes(headers, data),
        "content_type": "text/csv; charset=utf-8",
    }


__all__ = [
    "EXPORT_METRICS",
    "RANGES",
    "alerts_report",
    "dashboard",
    "dues_api",
    "dues_report",
    "export_csv",
    "fuel_anomalies_report",
    "machine_report",
    "resolve_range",
]
