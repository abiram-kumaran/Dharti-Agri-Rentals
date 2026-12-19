"""Seed the default AppSetting rows (docs/03 §Config).

Uses ``apps.get_model`` (never imports the live model) so the migration keeps working if
the model changes later. Values mirror apps/accounts/defaults.py.
"""

from django.db import migrations

DEFAULTS = {
    "HANDLING_BUFFER_MIN": (30, "Minutes of handling buffer padded on each side of a job"),
    "WORKDAY_START": ("06:00", "Earliest work start (IST)"),
    "WORKDAY_END": ("18:30", "Latest work end (IST)"),
    "MAX_JOB_HOURS": (16, "Maximum allowed hour-meter delta for a single job"),
    "MAX_BOOKING_HOURS": (12, "Maximum estimated hours per booking"),
    "MIN_BILLABLE_HOURS": (1.0, "Minimum billable hours for HOUR-priced services"),
    "HOUR_ROUNDING": (0.25, "Hour quantity rounding step"),
    "DISCREPANCY_PCT": (15, "Flag job when |recorded-claimed|/claimed exceeds this %"),
    "GPS_TOLERANCE_PCT": (10, "Displayed GPS/estimate tolerance note on proof screens"),
    "METER_GAP_HOURS": (1.0, "Flag when start meter differs from machine engine hours by more"),
    "SERVICE_DUE_SOON_HOURS": (20, "Hours before service interval at which DUE_SOON shows"),
    "SERVICE_HARD_STOP_EXTRA_HOURS": (
        100,
        "Hours past interval at which a machine is hard-stopped by the allocator",
    ),
    "TOOL_DEPOSIT": (1000, "Deposit held per small-tool checkout"),
    "TOOL_DAILY_RATE": (300, "Small-tool rental rate per day"),
    "TOOL_LATE_FEE_PER_DAY": (300, "Small-tool late fee per day"),
    "TOOL_MAX_UNPAID": (2000, "Maximum unpaid dues allowed at tool checkout"),
    "TOOL_REPLACEMENT_VALUE": (2500, "Default charge when a tool is lost"),
    "REMINDER_DAYS": ([0, 7, 21], "Days after due date for reminder levels 1/2/3"),
    "INVOICE_DUE_DAYS": (30, "Days after issue date that an invoice is due"),
    "OTP_TTL_MIN": (15, "OTP validity in minutes"),
    "TRAVEL_SPEED_KMPH": (25, "Average travel speed used for haversine travel estimates"),
    "TRAVEL_PAD_MIN": (10, "Fixed padding minutes added to travel estimates"),
    "REAPER_FOLLOWUP_DAYS": (3, "Days after combine job to suggest straw reaping"),
    "DASHBOARD_SEASON_START": (
        {"soybean": "06-15", "wheat": "11-01"},
        "Season start dates (MM-DD) for dashboard season range",
    ),
    "ROUNDING": ("ROUND_HALF_UP", "Money rounding mode"),
}


def seed_defaults(apps, schema_editor):
    AppSetting = apps.get_model("accounts", "AppSetting")
    for key, (value, description) in DEFAULTS.items():
        AppSetting.objects.get_or_create(
            key=key, defaults={"value": value, "description": description}
        )


def unseed_defaults(apps, schema_editor):
    AppSetting = apps.get_model("accounts", "AppSetting")
    AppSetting.objects.filter(key__in=DEFAULTS.keys()).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_defaults, reverse_code=unseed_defaults),
    ]
