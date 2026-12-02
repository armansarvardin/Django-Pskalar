from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import formats, timezone, translation
from django.utils.translation import gettext as _

from .models import Rental


@shared_task(
    name="rental.send_confirmation",
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    max_retries=3,
)
def send_confirmation(rental_id):
    rental = (
        Rental.objects.select_related("customer")
        .filter(
            pk=rental_id,
            deleted_at__isnull=True,
            status__in=Rental.BLOCKING_STATUSES,
        )
        .first()
    )
    if not rental or not rental.customer_id or not rental.customer.email:
        return None
    with translation.override(rental.customer.preferred_language):
        subject = _("Rental confirmation")
        message = _("Rental #%(id)s is confirmed until %(end)s.") % {
            "id": rental.pk,
            "end": formats.date_format(timezone.localtime(rental.end_at), "DATETIME_FORMAT"),
        }
        send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [rental.customer.email])
        return message


@shared_task(
    name="rental.send_receipt",
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    max_retries=3,
)
def send_receipt(rental_id):
    rental = (
        Rental.objects.select_related("customer")
        .filter(
            pk=rental_id,
            status=Rental.Status.COMPLETED,
        )
        .first()
    )
    if not rental or not rental.customer_id or not rental.customer.email:
        return None
    with translation.override(rental.customer.preferred_language):
        subject = _("Rental receipt")
        message = _("Rental #%(id)s returned. Total: %(total)s KZT.") % {
            "id": rental.pk,
            "total": formats.number_format(rental.total_price, decimal_pos=2),
        }
        send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [rental.customer.email])
        return message


@shared_task(name="rental.expire_uncollected")
def expire_uncollected():
    now = timezone.now()
    return Rental.objects.filter(
        deleted_at__isnull=True,
        status=Rental.Status.PENDING,
        end_at__lte=now,
    ).update(status=Rental.Status.CANCELED, updated_at=now)
