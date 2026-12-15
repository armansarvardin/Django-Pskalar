from __future__ import annotations

import math
from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.constraints import CheckConstraint, UniqueConstraint
from django.db.models.enums import TextChoices
from django.db.models.fields import (
    BooleanField,
    CharField,
    DateTimeField,
    DecimalField,
    PositiveIntegerField,
    TextField,
)
from django.db.models.fields.related import ForeignKey
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import AbstractBaseModel


class Console(AbstractBaseModel):
    class Platform(models.TextChoices):
        PS4 = "PlayStation 4", "PlayStation 4"
        PS5 = "PlayStation 5", "PlayStation 5"

    class Status(models.TextChoices):
        AVAILABLE = "Available", _("Available")
        MAINTENANCE = "In maintenance", _("In maintenance")
        RETIRED = "Retired", _("Retired")
        TAKEN = "Taken", _("Taken")

    name = CharField(_("Name"), max_length=100)
    platform = CharField(_("Platform"), max_length=25, choices=Platform.choices)
    serial_number = CharField(_("Serial number"), max_length=100, unique=True)
    status = CharField(_("Status"), max_length=25, choices=Status.choices, default=Status.AVAILABLE)
    deposit = DecimalField(_("Deposit"), max_digits=10, decimal_places=2, default=2)
    gamepads_included = PositiveIntegerField(_("Included controllers"), default=2)
    notes = TextField(_("Notes"), blank=True)

    def __str__(self) -> str:
        return f"{self.name} ({self.platform})"

    def has_open_rental(self):
        return self.status == self.Status.TAKEN or self.rental_items.filter(
            deleted_at__isnull=True, rental__deleted_at__isnull=True,
            rental__status__in=Rental.BLOCKING_STATUSES,
        ).exists()

    def is_free_between(
        self, start_at: datetime, end_at: datetime, exclude_rental: Rental | None = None
    ) -> bool:
        """Check overlapping pending/active rentals; adjacent intervals are allowed"""
        qs = RentalItem.objects.filter(
            console=self,
            deleted_at__isnull=True,
            rental__deleted_at__isnull=True,
            rental__status__in=Rental.BLOCKING_STATUSES,
            rental__start_at__lt=end_at,
            rental__end_at__gt=start_at,
        )
        if exclude_rental is not None and exclude_rental.pk is not None:
            qs = qs.exclude(rental=exclude_rental)
        return not qs.exists()

    class Meta:
        ordering = ["platform", "name"]
        verbose_name = _("Console")
        verbose_name_plural = _("Consoles")


class ConsolePrice(AbstractBaseModel):
    console = ForeignKey(Console, on_delete=models.CASCADE, related_name="prices", verbose_name=_("Console"))
    name = CharField(_("Name"), max_length=50)
    duration_minutes = PositiveIntegerField(_("Duration in minutes"), validators=[MinValueValidator(1)])
    price = models.DecimalField(
        _("Price"), max_digits=10, decimal_places=2, validators=[MinValueValidator(0)]
    )
    is_active = BooleanField(_("Tariff is active"), default=True)

    class Meta:
        verbose_name = _("Tariff")
        verbose_name_plural = _("Tariffs")
        ordering = ["console", "duration_minutes"]
        constraints = [
            UniqueConstraint(
                fields=["console", "duration_minutes"],
                condition=Q(deleted_at__isnull=True),
                name="unique_duration_per_console",
            ),
            CheckConstraint(
                condition=Q(duration_minutes__gt=0), name="price_duration_positive"
            ),
            CheckConstraint(
                condition=Q(price__gte=0), name="console_price_nonnegative"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.console.name} = {self.name}: {self.price}"


class Rental(AbstractBaseModel):
    class Status(TextChoices):
        PENDING = "Pending", _("Pending")
        ACTIVE = "Active", _("Active")
        COMPLETED = "Completed", _("Completed")
        CANCELED = "Canceled", _("Canceled")

    BLOCKING_STATUSES = [
        Status.PENDING,
        Status.ACTIVE,
    ]

    customer = ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="rentals",
        verbose_name=_("Customer"),
        null=True,
        blank=True,
    )
    customer_name = CharField(_("Customer name"), max_length=100, blank=True, help_text=_("Walk-in customer name"))
    customer_phone = CharField(_("Customer phone"), max_length=20, blank=True, help_text=_("Walk-in customer phone"))

    status = CharField(_("Status"), max_length=25, choices=Status.choices, default=Status.PENDING)
    start_at = DateTimeField(_("Start time"))
    end_at = DateTimeField(_("End time"))
    returned_at = DateTimeField(_("Returned at"), null=True, blank=True)
    delivery_address = TextField(_("Delivery address"), blank=True)
    deposit_amount = DecimalField(_("Total deposit"), max_digits=10, decimal_places=2, default=0)
    notes = TextField(_("Notes"), blank=True)

    class Meta:
        verbose_name = _("Rental")
        verbose_name_plural = _("Rentals")
        ordering = ["-start_at"]

        constraints = [
            CheckConstraint(
                condition=Q(end_at__gt=F("start_at")), name="rental_end_after_start"
            )
        ]

    def __str__(self) -> str:
        name = self.customer or self.customer_name or _("Walk-in")
        return f"#{self.pk} - {name} ({self.get_status_display()})"

    def clean(self) -> None:
        super().clean()
        if self.start_at and self.end_at and self.end_at <= self.start_at:
            raise ValidationError({"end_at": _("End date must be after start date")})

        if self.start_at and self.returned_at and self.returned_at < self.start_at:
            raise ValidationError({"returned_at": _("Return cannot be before start")})

    @property
    def billable_end(self) -> datetime:
        return self.returned_at or self.end_at

    @property
    def duration_minutes(self) -> float:
        return (self.billable_end - self.start_at).total_seconds() / 60

    @property
    def total_price(self) -> Decimal:
        return sum(
            (item.subtotal for item in self.items.all() if item.deleted_at is None),
            Decimal("0"),
        )


class RentalItem(AbstractBaseModel):
    rental = models.ForeignKey(
        Rental,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name=_("Rental"),
    )
    console = ForeignKey(Console, on_delete=models.CASCADE, related_name="rental_items", verbose_name=_("Console"))
    pricing = ForeignKey(
        ConsolePrice,
        on_delete=models.SET_NULL,
        null=True,
        related_name="rental_items",
        verbose_name=_("Tariff"),
    )
    unit_minutes = PositiveIntegerField(_("Minutes per unit"), validators=[MinValueValidator(1)])
    unit_price = DecimalField(
        _("Unit price"), max_digits=10, decimal_places=2, validators=[MinValueValidator(0)]
    )
    returned_at = DateTimeField(_("Returned at"), null=True, blank=True)
    condition_notes = TextField(_("Condition notes"), blank=True)

    class Meta:
        verbose_name = _("Rental item")
        verbose_name_plural = _("Rental items")
        constraints = [
            UniqueConstraint(
                fields=["rental", "console"], condition=Q(deleted_at__isnull=True),
                name="unique_console_per_rental",
            ),
            CheckConstraint(
                condition=Q(unit_minutes__gt=0), name="item_duration_positive"
            ),
            CheckConstraint(
                condition=Q(unit_price__gte=0), name="item_price_nonegative"
            ),
        ]

    def __str__(self) -> str:
        return _("%(console)s in rental %(id)s") % {"console": self.console, "id": self.rental_id}

    @property
    def units(self) -> int:
        """
        Number of pricing units to charge, round up, minimum 1
        """
        return max(1, math.ceil(self.rental.duration_minutes / self.unit_minutes))

    @property
    def subtotal(self) -> Decimal:
        return self.unit_price * self.units

    def clean(self) -> None:
        super().clean()
        if not hasattr(self, "console") or not hasattr(self, "rental"):
            return  # The form already reports the missing field.

        existing_item = (
            self.pk is not None
            and RentalItem.objects.filter(
                pk=self.pk, console_id=self.console_id, rental_id=self.rental_id
            ).exists()
        )
        if self.pricing and self.pricing.console_id != self.console_id:
            raise ValidationError({"pricing": _("The tariff belongs to another console")})

        if self.pricing and not self.pricing.is_active and not existing_item:
            raise ValidationError({"pricing": _("The tariff is not available")})

        if not existing_item and self.console.status != Console.Status.AVAILABLE:
            raise ValidationError({"console": _("A console is not available")})

        if self.rental.start_at is None or self.rental.end_at is None:
            return  # The rental form already reports the missing dates.

        if not self.console.is_free_between(
            self.rental.start_at, self.rental.end_at, exclude_rental=self.rental
        ):
            raise ValidationError({"console": _("A console is not available")})
