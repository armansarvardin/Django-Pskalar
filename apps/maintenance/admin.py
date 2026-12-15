from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin

from apps.maintenance.models import MaintenanceProfile, MaintenanceTicket


@admin.register(MaintenanceProfile)
class MaintenanceProfileAdmin(ModelAdmin):
    list_display = ('user', 'preferred_language', 'updated_at')
    list_filter = ('preferred_language',)
    search_fields = ('user__email', 'user__first_name', 'user__last_name')
    readonly_fields = ('created_at', 'updated_at')


@admin.register(MaintenanceTicket)
class MaintenanceTicketAdmin(ModelAdmin):
    list_display = (
        'id',
        'title',
        'console',
        'status',
        'priority',
        'assigned_to',
        'created_at',
    )
    list_filter = ('status', 'priority', 'console__platform')
    search_fields = (
        'title',
        'description',
        'console__name',
        'console__serial_number',
        'reported_by__email',
        'assigned_to__email',
    )
    list_select_related = ('console', 'reported_by', 'assigned_to')
    readonly_fields = (
        'created_at',
        'updated_at',
        'deleted_at',
        'last_reminder_sent_at',
    )
    fieldsets = (
        (_('Problem'), {'fields': ('console', 'title', 'description', 'priority')}),
        (_('Translations'), {'fields': ('translations',)}),
        (_('Work status'), {
            'fields': (
                'status',
                'assigned_to',
                'resolution_notes',
                'last_reminder_sent_at',
            ),
        }),
        (_('People'), {'fields': ('reported_by',)}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at', 'deleted_at')}),
    )
