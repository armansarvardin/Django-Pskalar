import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("pskalar")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
app.conf.beat_schedule = {
    "expire-uncollected-rentals": {
        "task": "rental.expire_uncollected",
        "schedule": crontab(),  # Every minute, UTC
    },
    "maintenance-overdue-ticket-reminders": {
        "task": "apps.maintenance.tasks.send_overdue_maintenance_reminders",
        "schedule": crontab(hour=9, minute=0),
    },
}
