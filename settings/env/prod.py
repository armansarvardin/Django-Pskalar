from decouple import Csv, config

from settings.base import *  # noqa


DEBUG = False

ALLOWED_HOSTS = config("PSKALAR_ALLOWED_HOSTS", cast=Csv())

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("PSKALAR_POSTGRES_DB", cast=str),
        "USER": config("PSKALAR_POSTGRES_USER", cast=str),
        "PASSWORD": config("PSKALAR_POSTGRES_PASSWORD", cast=str),
        "HOST": config("PSKALAR_POSTGRES_HOST", cast=str),
        "PORT": config("PSKALAR_POSTGRES_PORT", cast=int),
    },
}
