from django.contrib import admin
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
    list_filter = ('role', 'is_staff', 'is_superuser', 'is_active')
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
