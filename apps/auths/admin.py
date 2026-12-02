from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm
from unfold.admin import ModelAdmin

from apps.auths.models import ClubUser


class ClubUserCreationForm(AdminUserCreationForm):
    class Meta:
        model = ClubUser
        fields = ('email',)


class ClubUserChangeForm(UserChangeForm):
    class Meta:
        model = ClubUser
        fields = '__all__'


@admin.register(ClubUser)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = ClubUserChangeForm
    add_form = ClubUserCreationForm
    list_display = ('email', 'first_name', 'last_name', 'phone_number', 'role', 'is_staff')
    list_filter = ('role', 'is_staff', 'is_superuser', 'is_active', ('deleted_at', admin.EmptyFieldListFilter))
    actions = ['restore_users']
    search_fields = ('email', 'first_name', 'last_name', 'phone_number')
    ordering = ('date_joined',)
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Personal info', {'fields': ('first_name', 'last_name', 'phone_number', 'address')}),
        ('Permissions', {'fields': ('role', 'is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Important dates', {'fields': ('last_login', 'date_joined', 'deleted_at')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'first_name', 'last_name', 'role', 'password1', 'password2'),
        }),
    )

    def delete_queryset(self, request: HttpRequest, queryset: QuerySet[ClubUser]) -> None:
        """Make "Delete selected" soft-delete too, like deleting one user."""
        queryset.soft_delete()

    @admin.action(description='Restore selected users')
    def restore_users(self, request: HttpRequest, queryset: QuerySet[ClubUser]) -> None:
        restored = 0
        for user in queryset.deleted():
            user.restore()
            restored += 1
        self.message_user(request, f'Restored {restored} user(s).', messages.SUCCESS)
