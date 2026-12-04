from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.finance.models import (
    DailyReport,
    Expense,
    Payment,
)

ZERO = Decimal("0.00")


def generate_daily_report(report_date):
    """
    Generate a daily report for the given date.
    """

    payments = Payment.objects.filter(
        status=Payment.Status.PAID,
        paid_at__date=report_date,
        deleted_at__isnull=True,
        rental__deleted_at__isnull=True,
    )

    expenses = Expense.objects.filter(
        created_at__date=report_date,
        deleted_at__isnull=True
    )

    gross_income = payments.aggregate(
        total=Sum("amount")
    )["total"] or ZERO

    commission_total = payments.aggregate(
        total=Sum("commission_amount")
    )["total"] or ZERO

    expenses_total = expenses.aggregate(
        total=Sum("amount")
    )["total"] or ZERO

    rentals_count = payments.values(
        "rental_id"
    ).distinct().count()

    cash_total = payments.filter(
        method__code="CASH"
    ).aggregate(
        total=Sum("amount")
    )["total"] or ZERO

    kaspi_total = payments.filter(
        method__code__in=["KASPI_QR", "KASPI_TRANSFER"]
    ).aggregate(
        total=Sum("amount")
    )["total"] or ZERO

    card_total = payments.filter(
        method__code="CARD"
    ).aggregate(
        total=Sum("amount")
    )["total"] or ZERO

    report, created = DailyReport.objects.update_or_create(
        date=report_date,
        defaults={
            "gross_income": gross_income,
            "commission_total": commission_total,
            "expenses_total": expenses_total,
            "net_profit": gross_income - commission_total - expenses_total,
            "rentals_count": rentals_count,
            "cash_total": cash_total,
            "kaspi_total": kaspi_total,
            "card_total": card_total,
        }
    )

    return report