"""Account services: settings updates (with audit) and worker heartbeat."""

from __future__ import annotations

from typing import Any

from apps.accounts.selectors import invalidate_setting
from apps.common.audit import audit
from apps.common.errors import ValidationFailed
from apps.common.permissions import require_role
from django.db import transaction


@transaction.atomic
def update_settings(actor: object, changes: dict[str, Any]) -> dict[str, Any]:
    """OWNER-only config update. Locks the AppSetting rows, validates keys, audits changes.

    Writes the whole set in one transaction; unknown keys are rejected (no silent typos).
    """
    require_role(actor, "OWNER")
    from apps.accounts.models import AppSetting

    if not isinstance(changes, dict) or not changes:
        raise ValidationFailed(
            "No settings provided.", fields={"settings": ["Send at least one key."]}
        )
    keys = list(changes.keys())
    rows = list(AppSetting.objects.select_for_update().filter(key__in=keys).order_by("key"))
    found = {row.key for row in rows}
    unknown = [k for k in keys if k not in found]
    if unknown:
        raise ValidationFailed(
            "Unknown setting key.",
            fields={k: ["Unknown setting."] for k in unknown},
        )
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    for row in rows:
        before[row.key] = row.value
        row.value = changes[row.key]
        after[row.key] = row.value
    AppSetting.objects.bulk_update(rows, ["value"])
    for key in keys:
        invalidate_setting(key)
    audit(actor, "AppSetting", "config", "UPDATE", before=before, after=after)
    return after


def record_worker_heartbeat() -> None:
    from apps.accounts.models import AppSetting
    from django.utils import timezone

    AppSetting.objects.update_or_create(
        key="WORKER_HEARTBEAT",
        defaults={
            "value": timezone.now().isoformat(),
            "description": "Last time run_worker checked in (system managed)",
        },
    )


__all__ = ["record_worker_heartbeat", "update_settings"]
