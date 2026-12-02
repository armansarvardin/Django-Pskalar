from typing import Any

from django.conf import settings
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db.models import CharField, EmailField
from django.db.models.enums import TextChoices
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import AbstractBaseModel


class CustomUserManager(BaseUserManager['ClubUser']):
    use_in_migrations = True

    def create_user(self, email: str, password: str | None = None, **extra_fields: Any) -> 'ClubUser':
        if not email:
            raise ValueError("Email is not given")
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        user = self.model(email=self.normalize_email(email).lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str | None = None, **extra_fields: Any) -> 'ClubUser':
        extra_fields.setdefault('role', ClubUser.UserRole.OWNER)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_staff', True)
        if not extra_fields['is_staff'] or not extra_fields['is_superuser']:
            raise ValueError('Superuser must be staff and superuser')
        return self.create_user(email, password, **extra_fields)


class ClubUser(AbstractUser, AbstractBaseModel):
    """Custom user model that logs in by email and supports soft-delete."""
    class UserRole(TextChoices):
        ADMIN = "admin"
        GUEST = "guest"
        OWNER = "owner"

    username = None
    email = EmailField(unique=True)
    phone_number = CharField(max_length=20, blank=True)
    address = CharField(max_length=255, blank=True)
    preferred_language = CharField(
        max_length=10, choices=settings.LANGUAGES, default='en', verbose_name=_('Preferred language'),
    )
    role = CharField(
        max_length=10,
        choices=UserRole,
        default=UserRole.GUEST
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    objects = CustomUserManager()

    class Meta:
        ordering = ['date_joined']

    def __str__(self) -> str:
        return self.get_full_name() or self.email

    def delete(self, *args: Any, **kwargs: Any) -> None:
        self.deleted_at = timezone.now()
        self.is_active = False
        self.save(update_fields=["deleted_at", "is_active"])
