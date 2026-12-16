from datetime import timedelta
from smtplib import SMTPException
from typing import Optional

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db.models.deletion import ProtectedError
from django.utils import timezone, translation
from django.utils.translation import gettext

from apps.auths import verification
from apps.auths.models import ClubUser

UNVERIFIED_LIFETIME = timedelta(hours=24)


def build_verification_email(user: ClubUser, code: str) -> tuple[str, str]:
    """Subject and body of the code email, in the user's own language."""
    with translation.override(user.preferred_language):
        subject: str = gettext("Your PSkalar verification code")
        message: str = gettext(
            "Hello %(name)s,\n\n"
            "Your PSkalar verification code is: %(code)s\n\n"
            "The code expires in %(minutes)s minutes. "
            "If you did not sign up for PSkalar, you can ignore this email."
        ) % {
            'name': user.first_name or user.email,
            'code': code,
            'minutes': verification.CODE_TTL // 60,
        }
    return subject, message


@shared_task(
    name="auths.send_verification_code",
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    max_retries=3,
)
def send_verification_code(user_id: int) -> Optional[str]:
    user: Optional[ClubUser] = (
        ClubUser.objects.awaiting_verification().filter(pk=user_id).first()
    )
    if user is None:
        return None
    code: str = verification.issue_code(user.pk)
    subject, message = build_verification_email(user, code)
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [user.email])
    return f'Verification code sent to user #{user.pk}'


@shared_task(name='auths.purge_unverified_users')
def purge_unverified_users() -> int:
    """Hard-delete accounts not verified within UNVERIFIED_LIFETIME."""
    cutoff = timezone.now() - UNVERIFIED_LIFETIME
    stale_ids: list[int] = list(
        ClubUser.objects.filter(
            is_email_verified=False, date_joined__lte=cutoff,
        ).values_list('pk', flat=True)
    )
    purged = 0
    for user_id in stale_ids:
        try:
            # QuerySet.delete() is a real DELETE
            # (Model.delete() would only soft-delete).
            deleted, _ = ClubUser.objects.filter(
                pk=user_id, is_email_verified=False,
            ).delete()
        except ProtectedError:
            continue
        if deleted:
            verification.forget_code(user_id)
            purged += 1
    return purged
