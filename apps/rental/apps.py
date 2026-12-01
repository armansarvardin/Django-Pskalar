from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class RentalConfig(AppConfig):
    name = 'apps.rental'
    label = "rental"
    verbose_name = _("Console rentals")

    def ready(self):
        from . import middleware  # noqa: F401 - register preference cache invalidation.
