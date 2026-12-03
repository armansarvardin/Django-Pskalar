from django.apps import AppConfig


class StoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = 'apps.store'
    label = "store"
    verbose_name = "Store"

    def ready(self) -> None:
        from apps.store import signals