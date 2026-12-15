# Python modules
from typing import Any, Self

# Django modules
from django.db.models import DateTimeField, Model, QuerySet
from django.utils import timezone as django_timezone
from django.utils.translation import gettext_lazy as _


class SoftDeleteQuerySet(QuerySet):
    """QuerySet with explicit soft-delete helpers.

    QuerySet.delete() stays a real DELETE on purpose: seed commands
    (seed_data --flush) rely on it to wipe tables.
    """

    def alive(self) -> Self:
        """Rows that are not soft-deleted."""
        return self.filter(deleted_at__isnull=True)

    def deleted(self) -> Self:
        """Rows that are soft-deleted."""
        return self.filter(deleted_at__isnull=False)

    def soft_delete(self, **extra_fields: Any) -> int:
        """Soft delete every row with one UPDATE and return how many changed."""
        now = django_timezone.now()
        return self.alive().update(deleted_at=now, updated_at=now, **extra_fields)


class AbstractBaseModel(Model):
    """
    Abstract base model with common fields.
    """

    created_at = DateTimeField(
        auto_now_add=True,
        verbose_name=_("created at"),
    )
    updated_at = DateTimeField(
        auto_now=True,
        verbose_name=_("updated at"),
    )
    deleted_at = DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("deleted at"),
    )

    objects = SoftDeleteQuerySet.as_manager()

    class Meta:
        """Meta class for AbstractBaseModel."""

        abstract = True

    def soft_delete(self, *extra_fields: str) -> None:
        """Set deleted_at and save only the changed columns (plus updated_at)."""
        self.deleted_at = django_timezone.now()
        self.save(update_fields=["deleted_at", "updated_at", *extra_fields])

    def restore(self, *extra_fields: str) -> None:
        """Undo a soft delete."""
        self.deleted_at = None
        self.save(update_fields=["deleted_at", "updated_at", *extra_fields])

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        """Soft delete instead of a real DELETE; keeps Model.delete()'s return shape."""
        self.soft_delete()
        return 1, {self._meta.label: 1}
