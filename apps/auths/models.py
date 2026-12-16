from typing import Any, Self

from django.conf import settings
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db.models import CharField, EmailField
from django.db.models.enums import TextChoices
from django.db.models.fields import BooleanField
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import AbstractBaseModel, SoftDeleteQuerySet


class ClubUserQuerySet(SoftDeleteQuerySet):
    def soft_delete(self, **extra_fields: Any) -> int:
        """A soft-deleted user must not be able to log in."""
        return super().soft_delete(is_active=False, **extra_fields)

    def awaiting_verification(self) -> Self:
        return self.alive().filter(is_active=True, is_email_verified=False)


_ClubUserBaseManager = BaseUserManager.from_queryset(ClubUserQuerySet)


class CustomUserManager(_ClubUserBaseManager):  # type: ignore[misc,valid-type]
    use_in_migrations = True

    def create_user(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,
    ) -> 'ClubUser':
        if not email:
            raise ValueError("Email is not given")
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        user = self.model(
            email=self.normalize_email(email).lower(), **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,
    ) -> 'ClubUser':
        extra_fields.setdefault('role', ClubUser.UserRole.OWNER)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_staff', True)
        if not extra_fields['is_staff'] or not extra_fields['is_superuser']:
            raise ValueError('Superuser must be staff and superuser')
        return self.create_user(email, password, **extra_fields)


class ClubUser(AbstractUser, AbstractBaseModel):
    """Custom user model that logs in by email and supports soft-delete."""

    class UserRole(TextChoices):
        ADMIN = "admin", _("Admin")
        GUEST = "guest", _("Guest")
        OWNER = "owner", _("Owner")

    username = None
    email = EmailField(unique=True, verbose_name=_('email'))
    phone_number = CharField(
        max_length=20, blank=True, verbose_name=_('phone number'),
    )
    address = CharField(
        max_length=255, blank=True, verbose_name=_('address'),
    )
    preferred_language = CharField(
        max_length=10,
        choices=settings.LANGUAGES,
        default='en',
        verbose_name=_('Preferred language'),
    )
    role = CharField(
        max_length=10,
        choices=UserRole,
        default=UserRole.GUEST,
        verbose_name=_('role'),
    )
    is_email_verified = BooleanField(
        default=True, verbose_name=_("Email verified"),
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    objects = CustomUserManager()

    class Meta:
        verbose_name = _('club user')
        verbose_name_plural = _('club users')
        ordering = ['date_joined']

    def __str__(self) -> str:
        return self.get_full_name() or self.email

    def soft_delete(self, *extra_fields: str) -> None:
        """A soft-deleted user must not be able to log in."""
        self.is_active = False
        super().soft_delete("is_active", *extra_fields)

    def restore(self, *extra_fields: str) -> None:
        self.is_active = True
        super().restore("is_active", *extra_fields)
