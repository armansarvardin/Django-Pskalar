from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext, gettext_lazy as _, pgettext_lazy

from apps.abstracts.models import AbstractBaseModel
from apps.rental.models import Console


class MaintenanceTicket(AbstractBaseModel):
    class Status(models.TextChoices):
        OPEN = 'OPEN', _('Open')
        IN_PROGRESS = 'IN_PROGRESS', _('In progress')
        COMPLETED = 'COMPLETED', _('Completed')
        CANCELED = 'CANCELED', _('Canceled')

    class Priority(models.TextChoices):
        LOW = 'LOW', pgettext_lazy('priority', 'Low')
        NORMAL = 'NORMAL', pgettext_lazy('priority', 'Normal')
        HIGH = 'HIGH', pgettext_lazy('priority', 'High')
        URGENT = 'URGENT', pgettext_lazy('priority', 'Urgent')

    console = models.ForeignKey(
        Console,
        on_delete=models.PROTECT,
        related_name='maintenance_tickets',
        help_text=_('The console that needs repair or inspection.'),
        verbose_name=_('console'),
    )
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reported_maintenance_tickets',
        help_text=_('The signed-in user who reported the problem.'),
        verbose_name=_('reported by'),
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_maintenance_tickets',
        help_text=_('The staff member responsible for the repair.'),
        verbose_name=_('assigned to'),
    )
    title = models.CharField(max_length=120, verbose_name=_('title'))
    description = models.TextField(
        help_text=_('Describe the problem or the inspection that is needed.'),
        verbose_name=_('description'),
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        verbose_name=_('status'),
    )
    priority = models.CharField(
        max_length=10,
        choices=Priority.choices,
        default=Priority.NORMAL,
        verbose_name=_('priority'),
    )
    resolution_notes = models.TextField(
        blank=True,
        default='',
        help_text=_('What was repaired or checked before closing the ticket.'),
        verbose_name=_('resolution notes'),
    )
    translations = models.JSONField(
        blank=True,
        default=dict,
        help_text=_(
            'Optional Russian and Kazakh translations for title, description, '
            'and resolution notes.'
        ),
        verbose_name=_('translations'),
    )
    last_reminder_sent_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_('When the last overdue reminder was sent to the technician.'),
        verbose_name=_('last reminder sent at'),
    )

    class Meta:
        verbose_name = _('maintenance ticket')
        verbose_name_plural = _('maintenance tickets')
        ordering = ('-created_at',)
        permissions = [
            (
                'manage_all_maintenance_tickets',
                'Can manage all maintenance tickets',
            ),
            (
                'view_all_maintenance_tickets',
                'Can view all maintenance tickets',
            ),
            (
                'assign_maintenance_tickets',
                'Can assign maintenance tickets',
            ),
            (
                'close_maintenance_tickets',
                'Can complete or cancel maintenance tickets',
            ),
        ]
        indexes = [
            models.Index(
                fields=('status', 'created_at'),
                name='maint_status_created_idx',
            ),
        ]

    def __str__(self) -> str:
        return gettext('Ticket #%(id)s: %(title)s') % {
            'id': self.pk,
            'title': self.title,
        }

    def clean(self) -> None:
        super().clean()
        missing_translations = []
        required_fields = ['title', 'description']
        if self.resolution_notes.strip():
            required_fields.append('resolution_notes')

        for language in ('ru', 'kk'):
            translations = (
                self.translations
                if isinstance(self.translations, dict)
                else {}
            )
            translated_text = translations.get(language, {})
            for field in required_fields:
                translated_value = (
                    translated_text.get(field)
                    if isinstance(translated_text, dict)
                    else None
                )
                if (
                    not isinstance(translated_value, str)
                    or not translated_value.strip()
                ):
                    missing_translations.append(f'{language}.{field}')
        if missing_translations:
            raise ValidationError({
                'translations': (
                    gettext('Add a translation for each required language: %(fields)s')
                    % {'fields': ', '.join(missing_translations)}
                ),
            })


class MaintenanceProfile(models.Model):
    class Language(models.TextChoices):
        ENGLISH = 'en', _('English')
        RUSSIAN = 'ru', _('Russian')
        KAZAKH = 'kk', _('Kazakh')

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='maintenance_profile',
        verbose_name=_('user'),
    )
    preferred_language = models.CharField(
        max_length=2,
        choices=Language.choices,
        default=Language.ENGLISH,
        verbose_name=_('preferred language'),
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_('created at'))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_('updated at'))

    class Meta:
        verbose_name = _('maintenance profile')
        verbose_name_plural = _('maintenance profiles')

    def __str__(self) -> str:
        return f'{self.user.email} ({self.get_preferred_language_display()})'
