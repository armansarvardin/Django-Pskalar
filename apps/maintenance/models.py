from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.abstracts.models import AbstractBaseModel
from apps.rental.models import Console


class MaintenanceTicket(AbstractBaseModel):
    class Status(models.TextChoices):
        OPEN = 'OPEN', 'Open'
        IN_PROGRESS = 'IN_PROGRESS', 'In progress'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELED = 'CANCELED', 'Canceled'

    class Priority(models.TextChoices):
        LOW = 'LOW', 'Low'
        NORMAL = 'NORMAL', 'Normal'
        HIGH = 'HIGH', 'High'
        URGENT = 'URGENT', 'Urgent'

    console = models.ForeignKey(
        Console,
        on_delete=models.PROTECT,
        related_name='maintenance_tickets',
        help_text='The console that needs repair or inspection.',
    )
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reported_maintenance_tickets',
        help_text='The signed-in user who reported the problem.',
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_maintenance_tickets',
        help_text='The staff member responsible for the repair.',
    )
    title = models.CharField(max_length=120)
    description = models.TextField(
        help_text='Describe the problem or the inspection that is needed.',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
    )
    priority = models.CharField(
        max_length=10,
        choices=Priority.choices,
        default=Priority.NORMAL,
    )
    resolution_notes = models.TextField(
        blank=True,
        default='',
        help_text='What was repaired or checked before closing the ticket.',
    )
    translations = models.JSONField(
        blank=True,
        default=dict,
        help_text=(
            'Optional Russian and Kazakh translations for title, description, '
            'and resolution notes.'
        ),
    )
    last_reminder_sent_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='When the last overdue reminder was sent to the technician.',
    )

    class Meta:
        verbose_name = 'maintenance ticket'
        verbose_name_plural = 'maintenance tickets'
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
        return f'Ticket #{self.pk}: {self.title}'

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
                    'Add a translation for each required language: '
                    + ', '.join(missing_translations)
                ),
            })


class MaintenanceProfile(models.Model):
    class Language(models.TextChoices):
        ENGLISH = 'en', 'English'
        RUSSIAN = 'ru', 'Russian'
        KAZAKH = 'kk', 'Kazakh'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='maintenance_profile',
    )
    preferred_language = models.CharField(
        max_length=2,
        choices=Language.choices,
        default=Language.ENGLISH,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'maintenance profile'
        verbose_name_plural = 'maintenance profiles'

    def __str__(self) -> str:
        return f'{self.user.email} ({self.get_preferred_language_display()})'
