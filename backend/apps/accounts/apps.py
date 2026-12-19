from django.apps import AppConfig
from django.db.models.signals import post_migrate


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"
    label = "accounts"

    def ready(self) -> None:
        from apps.accounts.receivers import reseed_default_settings

        # Migration 0002 seeds AppSetting on a clean DB. Re-seeding on post_migrate also
        # restores defaults after `manage.py flush` / `demo_reset` / pytest DB teardown.
        post_migrate.connect(
            reseed_default_settings,
            sender=self,
            dispatch_uid="accounts_reseed_default_settings",
        )
