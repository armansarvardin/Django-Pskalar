# Python modules
from datetime import timedelta

# Third-party modules
from corsheaders.defaults import default_headers
from decouple import Csv, config
from django.utils.translation import gettext_lazy as _


# ---------------------------------------
# Environment variables
#
SECRET_KEY = config("PSKALAR_SECRET_KEY", cast=str)
ENV_ID = config("PSKALAR_ENV_ID", cast=str)

# ---------------------------------------
# Redis | Cache | Celery
#
REDIS_URL = config("PSKALAR_REDIS_URL", default="redis://127.0.0.1:6384", cast=str).rstrip("/")
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": f"{REDIS_URL}/0",
        "KEY_PREFIX": "pskalar",
        "OPTIONS": {
            "IGNORE_EXCEPTIONS": True,
            "SOCKET_CONNECT_TIMEOUT": 0.5,
            "SOCKET_TIMEOUT": 0.5,
        },
    },
}
CELERY_BROKER_URL = f"{REDIS_URL}/1"
CELERY_RESULT_BACKEND = f"{REDIS_URL}/2"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "UTC"

# ---------------------------------------
# Email
#
MAILERS = {
    "default": {
        "BACKEND": config(
            "PSKALAR_EMAIL_BACKEND",
            default="django.core.mail.backends.console.EmailBackend",
            cast=str,
        ),
    },
}
DEFAULT_FROM_EMAIL = config(
    "PSKALAR_DEFAULT_FROM_EMAIL",
    default="maintenance@pskalar.local",
    cast=str,
)

# ---------------------------------------
# Django REST Framework settings
#
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
}

# ---------------------------------------
# Simple JWT configuration
#
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# ---------------------------------------
# CORS: frontends on other origins.
# Comma-separated list in .env, e.g. "http://localhost:3000".
#
CORS_ALLOWED_ORIGINS = config("PSKALAR_CORS_ALLOWED_ORIGINS", default="", cast=Csv())
# Without this the browser hides our token headers from JavaScript.
CORS_EXPOSE_HEADERS = ["X-Access-Token", "X-Refresh-Token"]
CORS_ALLOW_HEADERS = (*default_headers, "x-refresh-token")

# ---------------------------------------
# Model translation
#
MODELTRANSLATION_FALLBACK_LANGUAGES = ("en",)

# ---------------------------------------
# Unfold admin
#
UNFOLD = {
    "SITE_TITLE": "Pskalar Admin",
    "SITE_HEADER": "Pskalar",
    "SITE_SYMBOL": "joystick",
    "SIDEBAR": {
        "navigation": [
            {
                "title": _("Users"),
                "icon": "people",
                "items": [
                    {
                        "title": _("Users"),
                        "icon": "person",
                        "link": "/admin/auths/clubuser/",
                    },
                ],
            },
            {
                "title": _("Rental"),
                "icon": "sports_esports",
                "items": [
                    {
                        "title": _("Consoles"),
                        "icon": "videogame_asset",
                        "link": "/admin/rental/console/",
                    },
                    {
                        "title": _("Console Prices"),
                        "icon": "sell",
                        "link": "/admin/rental/consoleprice/",
                    },
                    {
                        "title": _("Rentals"),
                        "icon": "receipt_long",
                        "link": "/admin/rental/rental/",
                    },
                    {
                        "title": _("Rental Items"),
                        "icon": "list_alt",
                        "link": "/admin/rental/rentalitem/",
                    },
                ],
            },
            {
                "title": _("Finance"),
                "icon": "payments",
                "items": [
                    {
                        "title": _("Shifts"),
                        "icon": "schedule",
                        "link": "/admin/finance/shift/",
                    },
                    {
                        "title": _("Payments"),
                        "icon": "credit_card",
                        "link": "/admin/finance/payment/",
                    },
                    {
                        "title": _("Expenses"),
                        "icon": "receipt_long",
                        "link": "/admin/finance/expense/",
                    },
                ],
            },
            {
                "title": _("Maintenance"),
                "icon": "build",
                "items": [
                    {
                        "title": _("Maintenance Tickets"),
                        "icon": "build",
                        "link": "/admin/maintenance/maintenanceticket/",
                    },
                    {
                        "title": _("Language Preferences"),
                        "icon": "translate",
                        "link": "/admin/maintenance/maintenanceprofile/",
                    },
                ],
            },
            {
                "title": _("Store"),
                "icon": "storefront",
                "items": [
                    {
                        "title": _("Categories"),
                        "icon": "category",
                        "link": "/admin/store/category/",
                    },
                    {
                        "title": _("Products"),
                        "icon": "inventory_2",
                        "link": "/admin/store/product/",
                    },
                    {
                        "title": _("Sales"),
                        "icon": "point_of_sale",
                        "link": "/admin/store/sale/",
                    },
                ],
            },
        ],
    },
}