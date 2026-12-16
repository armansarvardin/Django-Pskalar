import os

from celery import Celery
from celery.schedules import crontab

from settings.conf import ENV_ID


assert ENV_ID, "Environmental value is not set"

os.environ.setdefault("DJANGO_SETTINGS_MODULE", f"settings.env.{ENV_ID}")

app = Celery("pskalar")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
app.conf.beat_schedule = {
    "expire-uncollected-rentals": {
        "task": "rental.expire_uncollected",
        "schedule": crontab(),  # Every minute, UTC
    },
    "finance-daily-report": {
        "task": "finance.generate_yesterday_report",
        "schedule": crontab(hour=0, minute=10),  # Every day at 00:10, UTC
    },
    "purge-unverified-users": {
        "task": "auths.purge_unverified_users",
        "schedule": crontab(minute=0),  # Every hour, UTC
    },
    "store-daily-report": {
        "task": "store.send_daily_report",
        "schedule": crontab(hour=4, minute=0),  # 04:00 UTC = 09:00 in Astana
    },
}
