from datetime import timedelta
from decimal import Decimal
from smtplib import SMTPException
from typing import Optional

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db.models import DecimalField, F, Q, QuerySet, Sum
from django.utils import timezone, translation
from django.utils.translation import gettext

from apps.auths.models import ClubUser
from apps.store.caches import LowStockAlertCacheAccessor
from apps.store.models import Product, Sale, SaleItem


def get_active_users_with_email() -> QuerySet[ClubUser]:
    return ClubUser.objects.filter(
        is_active=True, deleted_at__isnull=True
    ).exclude(email="")


# ---------------------------------------------------------------
# Subtask 1: send_sale_receipt (on demand, after complete)
#
@shared_task(
    name="store.send_sale_receipt",
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    max_retries=3,
)
def send_sale_receipt(sale_id: int) -> Optional[str]:
    """Email the receipt to the customer, in the customer's language."""
    sale: Optional[Sale] = (
        Sale.objects.select_related("customer")
        .prefetch_related("items__product")
        .filter(
            pk=sale_id, status=Sale.Status.COMPLETED, deleted_at__isnull=True
        )
        .first()
    )
    if sale is None or sale.customer is None or not sale.customer.email:
        return None

    with translation.override(sale.customer.preferred_language):
        subject: str = gettext("Your receipt #%(id)s") % {"id": sale.pk}
        lines: list[str] = [gettext("Thank you for your purchase!"), ""]
        for item in sale.active_items:
            lines.append(
                gettext("%(quantity)s x %(product)s = %(subtotal)s KZT")
                % {
                    "quantity": item.quantity,
                    "product": item.product.name,
                    "subtotal": item.subtotal,
                }
            )
        lines.append("")
        lines.append(gettext("Total: %(total)s KZT") % {"total": sale.total})
        message: str = "\n".join(lines)

    send_mail(
        subject, message, settings.DEFAULT_FROM_EMAIL, [sale.customer.email]
    )
    return f"Receipt for sale #{sale.pk} sent to {sale.customer.email}"


# ---------------------------------------------------------------
# Subtask 2: notify_low_stock (on demand, after a sale)
#
@shared_task(
    name="store.notify_low_stock",
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    max_retries=3,
)
def notify_low_stock(product_id: int) -> Optional[str]:
    """Email the store staff that a product needs a restock.

    At most once a day per product.
    """
    product: Optional[Product] = Product.objects.filter(
        pk=product_id, deleted_at__isnull=True
    ).first()
    if product is None or not product.is_low_stock:
        return None
    if not LowStockAlertCacheAccessor.mark_sent(product.pk):
        return None  # already sent today

    staff: list[ClubUser] = list(
        get_active_users_with_email().filter(
            Q(role__in=(ClubUser.UserRole.ADMIN, ClubUser.UserRole.OWNER))
            | Q(is_staff=True)
            | Q(is_superuser=True)
        )
    )

    try:
        for user in staff:
            with translation.override(user.preferred_language):
                subject: str = gettext("Low stock: %(product)s") % {
                    "product": product.name
                }
                message: str = gettext(
                    "Only %(stock)s left of %(product)s (SKU %(sku)s). "
                    "Please restock."
                ) % {
                    "stock": product.stock,
                    "product": product.name,
                    "sku": product.sku,
                }
            send_mail(
                subject, message, settings.DEFAULT_FROM_EMAIL, [user.email]
            )
    except (SMTPException, OSError):
        LowStockAlertCacheAccessor.delete(
            product.pk
        )  # so the retry can send again
        raise

    return f"Low stock alert for {product.sku} sent to {len(staff)} staff"


# ---------------------------------------------------------------
# Subtask 3: daily_store_report (periodic, add to Beat)
#
@shared_task(name="store.send_daily_report")
def send_daily_store_report() -> str:
    """Every morning:

    the owners get yesterday's sales and the products to restock.
    """
    since = timezone.now() - timedelta(days=1)

    completed_sales = Sale.objects.filter(
        deleted_at__isnull=True,
        status=Sale.Status.COMPLETED,
        updated_at__gte=since,
    )
    sales_count: int = completed_sales.count()
    revenue: Decimal = SaleItem.objects.filter(
        deleted_at__isnull=True,
        sale__in=completed_sales,
    ).aggregate(
        total=Sum(
            F("quantity") * F("unit_price"),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
    )[
        "total"
    ] or Decimal(
        "0"
    )
    open_count: int = Sale.objects.filter(
        deleted_at__isnull=True, status=Sale.Status.OPEN
    ).count()
    low_products: list[Product] = list(
        Product.objects.filter(
            deleted_at__isnull=True,
            is_active=True,
            stock__lte=Product.LOW_STOCK_LIMIT,
        ).order_by("stock")
    )

    owners: list[ClubUser] = list(
        get_active_users_with_email().filter(
            Q(role=ClubUser.UserRole.OWNER) | Q(is_superuser=True)
        )
    )
    for owner in owners:
        with translation.override(owner.preferred_language):
            subject: str = gettext("Daily store report")
            lines: list[str] = [
                gettext("Store report for the last 24 hours"),
                "",
                gettext("Completed sales: %(count)s") % {"count": sales_count},
                gettext("Revenue: %(revenue)s KZT") % {"revenue": revenue},
                gettext("Sales still open: %(count)s") % {"count": open_count},
                "",
            ]
            if low_products:
                lines.append(gettext("Products to restock:"))
                for product in low_products:
                    lines.append(
                        f"- {product.name} ({product.sku}): {product.stock}"
                    )
            else:
                lines.append(gettext("All products are in stock."))
            message: str = "\n".join(lines)

        send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [owner.email])

    return (
        f"Report sent to {len(owners)} owners: "
        f"{sales_count} sales, {revenue} KZT"
    )
