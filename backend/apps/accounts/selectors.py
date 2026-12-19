"""Read helpers for settings and audit rows."""

from __future__ import annotations

from typing import Any

from apps.accounts.models import AppSetting, AuditLog
from django.core.cache import cache
from django.db import transaction

_CACHE_KEY = "app_setting:{key}"
_CACHE_TTL = 60


def get_setting(key: str) -> Any:
    """Return one config value from AppSetting. Raises KeyError if missing.

    Read through a 60 s cache; invalidate with ``invalidate_setting`` after PATCH.
    Inside an atomic block we read straight from the DB so uncommitted changes are seen.
    """
    if not transaction.get_connection().in_atomic_block:
        cached = cache.get(_CACHE_KEY.format(key=key))
        if cached is not None:
            return cached
    row = AppSetting.objects.filter(key=key).values_list("value", flat=True).first()
    if row is None:
        raise KeyError(f"AppSetting {key!r} is not configured")
    if not transaction.get_connection().in_atomic_block:
        cache.set(_CACHE_KEY.format(key=key), row, _CACHE_TTL)
    return row


def invalidate_setting(key: str) -> None:
    cache.delete(_CACHE_KEY.format(key=key))


def list_audit_logs(*, entity: str | None = None, entity_id: str | None = None):
    qs = AuditLog.objects.select_related("actor").all()
    if entity:
        qs = qs.filter(entity=entity)
    if entity_id:
        qs = qs.filter(entity_id=str(entity_id))
    return qs
