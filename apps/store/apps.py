from django.apps import AppConfig
from django.utils.translation import gettext_lazy


class StoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = 'apps.store'
    label = "store"
    verbose_name = gettext_lazy("Store")

    def ready(self) -> None:
        from apps.store import signals  # noqa: F401
