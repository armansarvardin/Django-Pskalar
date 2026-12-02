from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from .models import Console, ConsolePrice, Rental, RentalItem
from .permissions import can_manage_rentals


def visible_rentals(user):
    rentals = Rental.objects.filter(deleted_at__isnull=True)
    return rentals if can_manage_rentals(user) else rentals.filter(customer=user)


def require_pending(rental):
    if rental.status != Rental.Status.PENDING:
        raise ValidationError(_("Only a pending reservation can be changed."))


def available_console(console_id, rental):
    """Called inside the write transaction, before creating a line or handing it out."""
    console = (
        Console.objects.select_for_update()
        .filter(
            pk=console_id,
            deleted_at__isnull=True,
            status=Console.Status.AVAILABLE,
        )
        .first()
    )
    if console is None:
        raise ValidationError({"items": _("A console is not available")})
    still_out = (
        RentalItem.objects.filter(
            console=console,
            deleted_at__isnull=True,
            rental__deleted_at__isnull=True,
            rental__status=Rental.Status.ACTIVE,
        )
        .exclude(rental=rental)
        .exists()
    )
    if still_out or not console.is_free_between(rental.start_at, rental.end_at, rental):
        raise ValidationError({"items": _("A console is already booked")})
    return console


def add_item(rental, console, pricing, **notes):
    console = available_console(console.pk, rental)
    price = (
        ConsolePrice.objects.select_for_update()
        .filter(
            pk=pricing.pk,
            console=console,
            is_active=True,
            deleted_at__isnull=True,
            duration_minutes__gt=0,
            price__gte=0,
        )
        .first()
    )
    if price is None:
        raise ValidationError({"items": _("The tariff is not available")})
    if RentalItem.objects.filter(rental=rental, console=console, deleted_at__isnull=True).exists():
        raise ValidationError({"items": _("A console can only be included once")})
    item = RentalItem.objects.create(
        rental=rental,
        console=console,
        pricing=price,
        unit_minutes=price.duration_minutes,
        unit_price=price.price,
        **notes,
    )
    if rental.status == Rental.Status.ACTIVE:
        console.status = Console.Status.TAKEN
        console.save(update_fields=["status", "updated_at"])
    return item


def update_deposit(rental):
    deposit = rental.items.filter(deleted_at__isnull=True).aggregate(
        total=Sum("console__deposit", default=Decimal("0")),
    )["total"]
    if not 0 <= deposit <= Decimal("99999999.99"):
        raise ValidationError({"items": _("The total deposit is invalid")})
    rental.deposit_amount = deposit
    rental.save(update_fields=["deposit_amount", "updated_at"])


def pick_up(rental):
    require_pending(rental)
    now = timezone.now()
    if not rental.start_at <= now < rental.end_at:
        raise ValidationError(_("Pickup is outside the reservation period."))
    items = rental.items.filter(deleted_at__isnull=True).order_by("console_id")
    if not items.exists():
        raise ValidationError(_("The reservation has no consoles."))
    for item in items:
        console = available_console(item.console_id, rental)
        console.status = Console.Status.TAKEN
        console.save(update_fields=["status", "updated_at"])
    rental.start_at = now
    rental.status = Rental.Status.ACTIVE
    rental.save(update_fields=["start_at", "status", "updated_at"])


def record_return(rental):
    if rental.status != Rental.Status.ACTIVE:
        raise ValidationError(_("Only an active rental can be returned."))
    now = timezone.now()
    items = rental.items.filter(deleted_at__isnull=True)
    Console.objects.filter(pk__in=items.values("console_id"), status=Console.Status.TAKEN).update(
        status=Console.Status.AVAILABLE,
        updated_at=now,
    )
    items.update(returned_at=now, updated_at=now)
    rental.status = Rental.Status.COMPLETED
    rental.returned_at = now
    rental.save(update_fields=["status", "returned_at", "updated_at"])
