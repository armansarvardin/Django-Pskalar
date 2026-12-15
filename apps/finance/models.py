from django.conf import settings
from django.db import models
from django.utils.translation import gettext, gettext_lazy as _, pgettext_lazy

from apps.abstracts.models import AbstractBaseModel


class PaymentMethod(AbstractBaseModel):

    class Code(models.TextChoices):

        CASH = "CASH", _("Cash")
        KASPI_TRANSFER = "KASPI_TRANSFER", _("Kaspi Transfer")
        KASPI_QR = "KASPI_QR", _("Kaspi QR")
        CARD = "CARD", _("Bank Card")

    code = models.CharField(
        max_length=20,
        choices=Code.choices,
        unique=True,
        verbose_name=_("code"),
    )

    name = models.CharField(max_length=50, verbose_name=_("name"))

    commission_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        verbose_name=_("commission percent"),
    )

    requires_reference = models.BooleanField(default=False, verbose_name=_("requires reference"))

    is_active = models.BooleanField(default=True, verbose_name=_("is active"))

    class Meta:
        verbose_name = _("payment method")
        verbose_name_plural = _("payment methods")

    def __str__(self):
        return self.name

class Shift(AbstractBaseModel):

    class Status(models.TextChoices):
        OPEN = "OPEN", _("Open")
        CLOSED = "CLOSED", _("Closed")

    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="shifts",
        verbose_name=_("cashier"),
    )

    opened_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name=_("opened at"),
    )

    closed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("closed at"),
    )

    opening_cash = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name=_("opening cash"),
    )

    closing = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name=_("closing"),
    )

    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.OPEN,
        verbose_name=_("status"),
    )

    class Meta:
        verbose_name = _("shift")
        verbose_name_plural = _("shifts")

    def __str__(self):
        return gettext("shift #%(id)s - %(status)s") % {
            "id": self.pk,
            "status": self.get_status_display(),
        }

class Payment(AbstractBaseModel):

    class Status(models.TextChoices):
        PENDING = "PENDING", pgettext_lazy("payment", "Pending")
        PAID = "PAID", _("Paid")
        REFUNDED = "REFUNDED", _("Refunded")

    rental = models.ForeignKey(
        "rental.Rental",
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name=_("rental"),
    )

    shift = models.ForeignKey(
        "finance.Shift",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payments",
        verbose_name=_("shift"),
    )

    method = models.ForeignKey(
        PaymentMethod,
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name=_("method"),
    )

    amount = models.DecimalField(
        max_digits = 10,
        decimal_places=2,
        verbose_name=_("amount"),
    )

    commission_amount = models.DecimalField(
        max_digits = 10,
        decimal_places=2,
        default=0,
        verbose_name=_("commission amount"),
    )

    status = models.CharField(
        max_length = 10,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name=_("status"),
    )

    external_ref = models.CharField(
        max_length=64,
        blank=True,
        verbose_name=_("external ref"),
    )

    paid_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("paid at"),
    )

    class Meta:
        verbose_name = _("payment")
        verbose_name_plural = _("payments")

    def __str__(self):
        return gettext("Payment #%(id)s - %(amount)s tenge") % {
            "id": self.pk,
            "amount": self.amount,
        }

class Expense(AbstractBaseModel):

    class Category(models.TextChoices):
        RENT = "RENT", _("Rent")
        SALARY = "SALARY", _("Salary")
        UTILITIES = "UTILITIES", _("Utilities")
        SUPPLIES = "SUPPLIES", _("Supplies")
        REPAIR = "REPAIR", _("Repair")
        OTHER = "OTHER", _("Other")

    shift = models.ForeignKey(
        "finance.Shift",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="expenses",
        verbose_name=_("shift"),
    )

    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.OTHER,
        verbose_name=_("category"),
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name=_("amount"),
    )

    paid_from_cash = models.BooleanField(
        default=False,
        verbose_name=_("paid from cash"),
    )

    description = models.CharField(
        max_length=200,
        verbose_name=_("description"),
    )

    class Meta:
        verbose_name = _("expense")
        verbose_name_plural = _("expenses")

    def __str__(self):
        return gettext("%(category)s - %(amount)s tenge") % {
            "category": self.get_category_display(),
            "amount": self.amount,
        }

class DailyReport(AbstractBaseModel):

    date = models.DateField(
        unique=True,
        verbose_name=_("date"),
    )

    rentals_count = models.PositiveIntegerField(
        default=0,
        verbose_name=_("rentals count"),
    )

    gross_income = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name=_("gross income"),
    )

    cash_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name=_("cash total"),
    )

    kaspi_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name=_("kaspi total"),
    )

    card_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name=_("card total"),
    )

    commission_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name=_("commission total"),
    )

    expenses_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name=_("expenses total"),
    )

    net_profit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name=_("net profit"),
    )

    generated_at = models.DateTimeField(
        auto_now=True,
        verbose_name=_("generated at"),
    )

    class Meta:
        verbose_name = _("daily report")
        verbose_name_plural = _("daily reports")

    def __str__(self):
        return gettext("Daily Report - %(date)s") % {"date": self.date}

