from typing import Any

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db.models import CharField, EmailField
from django.db.models.enums import TextChoices

from apps.abstracts.models import AbstractBaseModel

class CustomUserManager(BaseUserManager['ClubUser']):
    def create_user(self, email: str, password: str | None, **extra_fields: Any) -> 'ClubUser':
        if not email:
            raise ValueError("Email is not given")
        user = self.model(self.normalize_email(email).lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str | None, **extra_fields: Any) -> 'ClubUser':
        extra_fields.setdefault('role', ClubUser.UserRole.OWNER)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_staff', True)
        if not extra_fields['is_staff'] or not extra_fields['is_superuser']:
            raise ValueError('Superuser must be staff and superuser')
        return self.create_superuser(email, password,  **extra_fields)


class ClubUser(AbstractUser, AbstractBaseModel):
    """Custom user model extending Django's AbstractUser with soft-delete."""
    class UserRole(TextChoices):
        ADMIN = "admin"
        GUEST = "guest"
        OWNER = "owner"

    email = EmailField()
    phone_number = CharField(max_length=20, blank=True)
    address = CharField(max_length=255, blank=True)
    role = CharField(
        max_length=10,
        choices=UserRole,
        default=UserRole.GUEST
    )
    REQUIRED_FIELDS = ["first_name", "last_name"]

    class Meta:
        ordering = ['date_joined']

    def __str__(self):
        return self.get_full_name() or self.username
