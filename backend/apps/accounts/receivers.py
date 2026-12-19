"""Signal receivers for accounts."""

from __future__ import annotations


def reseed_default_settings(sender, **kwargs) -> None:
    """Ensure default AppSetting rows exist after migrate/flush (idempotent)."""
    from django.db import connection

    if "accounts_appsetting" not in connection.introspection.table_names():
        return
    from apps.accounts.defaults import seed_app_settings

    seed_app_settings()
