from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class AuthsConfig(AppConfig):
    name = 'apps.auths'
    label = 'auths'
    verbose_name = _('Auths')
