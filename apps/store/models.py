from decimal import Decimal

from django.conf import settings
from django.db.models import (
    CASCADE,
    PROTECT,
    BooleanField,
    CharField,
    CheckConstraint,
    DecimalField,
    ForeignKey,
    Index,
    PositiveIntegerField,
    Q,
    TextChoices,
    TextField,
    UniqueConstraint,
)
from django.utils.translation import gettext, gettext_lazy

from apps.abstracts.models import AbstractBaseModel


class Category(AbstractBaseModel):
    """Group of products, e.g. Drinks or Snacks."""

    NAME_MAX_LEN = 50

    name = CharField(
        max_length=NAME_MAX_LEN,
        verbose_name=gettext_lazy("name"),
    )

    class Meta:
        verbose_name = gettext_lazy("category")
        verbose_name_plural = gettext_lazy("categories")
        ordering = ("id",)
        constraints = [
            UniqueConstraint(
                fields=("name",),
                condition=Q(deleted_at__isnull=True),
                name="unique_active_category_name",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Product(AbstractBaseModel):
    """One item the store sells, e.g. Coca-Cola 0.5 L."""

    NAME_MAX_LEN = 100
    SKU_MAX_LEN = 30
    LOW_STOCK_LIMIT = 5

    category = ForeignKey(
        to=Category,
        on_delete=PROTECT,
        related_name="products",
        verbose_name=gettext_lazy("category"),
    )
    name = CharField(
        max_length=NAME_MAX_LEN,
        verbose_name=gettext_lazy("name"),
    )
    sku = CharField(
        max_length=SKU_MAX_LEN,
        verbose_name=gettext_lazy("SKU"),
        help_text=gettext_lazy("Unique product code, e.g. DRK-COLA-05"),
    )
    description = TextField(
        blank=True,
        default="",
        verbose_name=gettext_lazy("description"),
    )
    price = DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name=gettext_lazy("price"),
    )
    stock = PositiveIntegerField(
        default=0,
        verbose_name=gettext_lazy("in stock"),
    )
    is_active = BooleanField(
        default=True,
        verbose_name=gettext_lazy("is on sale"),
    )

    class Meta:
        verbose_name = gettext_lazy("product")
        verbose_name_plural = gettext_lazy("products")
        ordering = ("id",)
        constraints = [
            UniqueConstraint(
                fields=("sku",),
                condition=Q(deleted_at__isnull=True),
                name="unique_active_product_sku",
            ),
            CheckConstraint(
                condition=Q(price__gte=0),
                name="product_price_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.sku})"

    @property
    def is_low_stock(self) -> bool:
        return self.stock <= self.LOW_STOCK_LIMIT


class Sale(AbstractBaseModel):
    """One purchase at the store counter."""

    STATUS_MAX_LEN = 10

    class Status(TextChoices):
        OPEN = "OPEN", gettext_lazy("Open")
        COMPLETED = "COMPLETED", gettext_lazy("Completed")
        CANCELED = "CANCELED", gettext_lazy("Canceled")

    cashier = ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=PROTECT,
        related_name="store_sales",
        verbose_name=gettext_lazy("cashier"),
    )
    customer = ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=PROTECT,
        null=True,
        blank=True,
        related_name="store_purchases",
        verbose_name=gettext_lazy("customer"),
    )
    status = CharField(
        max_length=STATUS_MAX_LEN,
        choices=Status,
        default=Status.OPEN,
        verbose_name=gettext_lazy("status"),
    )
    note = TextField(
        blank=True,
        default="",
        verbose_name=gettext_lazy("note"),
    )

    class Meta:
        verbose_name = gettext_lazy("sale")
        verbose_name_plural = gettext_lazy("sales")
        ordering = ("-id",)
        get_latest_by = "created_at"
        indexes = [
            Index(
                fields=("status", "created_at"),
                name="sale_status_created_idx",
            ),
        ]

    def __str__(self) -> str:
        return gettext("Sale #%(id)s") % {"id": self.pk}

    @property
    def active_items(self) -> list["SaleItem"]:
        """Items that are not soft-deleted."""
        return [item for item in self.items.all() if item.deleted_at is None]

    @property
    def total(self) -> Decimal:
        return sum(
            (item.subtotal for item in self.active_items),
            Decimal("0"),
        )


class SaleItem(AbstractBaseModel):
    """One product line inside a sale, e.g. 2 x Coca-Cola."""

    sale = ForeignKey(
        to=Sale,
        on_delete=CASCADE,
        related_name="items",
        verbose_name=gettext_lazy("sale"),
    )
    product = ForeignKey(
        to=Product,
        on_delete=PROTECT,
        related_name="sale_items",
        verbose_name=gettext_lazy("product"),
    )
    quantity = PositiveIntegerField(
        default=1,
        verbose_name=gettext_lazy("quantity"),
    )
    unit_price = DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name=gettext_lazy("price per item"),
        help_text=gettext_lazy("Price for one item at the moment of sale."),
    )

    class Meta:
        verbose_name = gettext_lazy("sale item")
        verbose_name_plural = gettext_lazy("sale items")
        ordering = ("id",)
        constraints = [
            UniqueConstraint(
                fields=("sale", "product"),
                condition=Q(deleted_at__isnull=True),
                name="unique_active_sale_product",
            ),
            CheckConstraint(
                condition=Q(quantity__gt=0),
                name="sale_item_quantity_positive",
            ),
            CheckConstraint(
                condition=Q(unit_price__gte=0),
                name="sale_item_price_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.quantity} x {self.product.name}"

    @property
    def subtotal(self) -> Decimal:
        return self.quantity * self.unit_price
