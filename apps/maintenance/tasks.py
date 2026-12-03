from datetime import timedelta
from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Q
from django.utils import timezone

from apps.auths.models import ClubUser
from apps.maintenance.models import MaintenanceTicket


@shared_task(
    autoretry_for=(OSError, SMTPException),
    retry_backoff=True,
    retry_kwargs={'max_retries': 3},
)
def send_ticket_created_notification(ticket_id: int) -> int:
    ticket = MaintenanceTicket.objects.select_related('console').get(
        pk=ticket_id,
        deleted_at__isnull=True,
    )
    recipient_emails = list(
        ClubUser.objects.filter(
            role__in=(
                ClubUser.UserRole.ADMIN,
                ClubUser.UserRole.OWNER,
            ),
            is_active=True,
        ).values_list('email', flat=True)
    )
    if not recipient_emails:
        raise ValueError('No active maintenance managers have an email address.')

    return send_mail(
        subject=f'New maintenance ticket #{ticket.pk}',
        message=(
            f'{ticket.title}\n'
            f'Console: {ticket.console}\n'
            f'Priority: {ticket.get_priority_display()}\n\n'
            f'{ticket.description}'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=recipient_emails,
        fail_silently=False,
    )


@shared_task(
    autoretry_for=(OSError, SMTPException),
    retry_backoff=True,
    retry_kwargs={'max_retries': 3},
)
def send_maintenance_assignment_notification(ticket_id: int) -> int:
    ticket = MaintenanceTicket.objects.select_related(
        'console',
        'assigned_to',
    ).get(
        pk=ticket_id,
        deleted_at__isnull=True,
    )
    if ticket.assigned_to is None:
        raise ValueError('Cannot notify a technician before assigning the ticket.')

    return send_mail(
        subject=f'Maintenance ticket #{ticket.pk} assigned to you',
        message=(
            f'{ticket.title}\n'
            f'Console: {ticket.console}\n'
            f'Priority: {ticket.get_priority_display()}\n\n'
            f'{ticket.description}'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[ticket.assigned_to.email],
        fail_silently=False,
    )


@shared_task(
    autoretry_for=(OSError, SMTPException),
    retry_backoff=True,
    retry_kwargs={'max_retries': 3},
)
def send_overdue_maintenance_reminders() -> int:
    now = timezone.now()
    reminder_cutoff = now - timedelta(days=1)
    tickets = MaintenanceTicket.objects.filter(
        deleted_at__isnull=True,
        status__in=(
            MaintenanceTicket.Status.OPEN,
            MaintenanceTicket.Status.IN_PROGRESS,
        ),
        assigned_to__isnull=False,
        created_at__lte=reminder_cutoff,
    ).filter(
        Q(last_reminder_sent_at__isnull=True)
        | Q(last_reminder_sent_at__lte=reminder_cutoff)
    ).select_related('console', 'assigned_to')

    reminders_sent = 0
    for ticket in tickets:
        send_mail(
            subject=f'Reminder: maintenance ticket #{ticket.pk} is still open',
            message=(
                f'{ticket.title}\n'
                f'Console: {ticket.console}\n'
                f'Status: {ticket.get_status_display()}\n\n'
                f'Please review and update this ticket.'
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[ticket.assigned_to.email],
            fail_silently=False,
        )
        MaintenanceTicket.objects.filter(pk=ticket.pk).update(
            last_reminder_sent_at=now,
        )
        reminders_sent += 1

    return reminders_sent
