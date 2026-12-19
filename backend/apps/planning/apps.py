from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed_defaults(sender, **kwargs):
    from apps.planning.defaults import seed_operation_windows

    seed_operation_windows()


class PlanningConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.planning"

    def ready(self) -> None:
        post_migrate.connect(_seed_defaults, sender=self)
