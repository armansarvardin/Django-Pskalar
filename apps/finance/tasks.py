import csv
from datetime import date, timedelta
from io import StringIO

from celery import shared_task
from django.utils import timezone

from apps.finance.models import DailyReport
from apps.finance.services import generate_daily_report


@shared_task(name="finance.generate_daily_report")
def generate_daily_report(report_date):
    """
    Celery task to generate a daily report for the given date.
    """
    report_date = date.fromisoformat(report_date)

    report = generate_daily_report(report_date)

    return {
        "report_id": report.pk,
        "date": report_date.isoformat(),
        "gross_income": str(report.gross_income),
        "net_profit": str(report.net_profit),
    }

@shared_task(name="finance.export_daily_report")
def export_daily_report_task(report_date):
    """
    Celery task to export a daily report to CSV format.
    """
    report = DailyReport.objects.get(
        date=date.fromisoformat(report_date),
        deleted_at__isnull=True
    )

    output = StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Date",
        "Rentals Count",
        "Gross Income",
        "Comission",
        "Expenses",
        "Net Profit"
    ])

    writer.writerow([
        report.date.isoformat(),
        report.rentals_count,
        report.gross_income,
        report.commission_total,
        report.expenses_total,
        report.net_profit,
    ])

    return output.getvalue()

@shared_task(name="finance.generate_yesterday_report")
def generate_yesterday_report():
    """
    Celery task to generate a daily report for yesterday's date.
    """
    yesterday = timezone.localdate() - timedelta(days=1)

    report = generate_daily_report(yesterday)

    return {
        "report_id": report.pk,
        "date": yesterday.isoformat(),
        "net_profit": str(report.net_profit),
    }