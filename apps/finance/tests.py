from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.finance.cache import FinanceReportCache
from apps.finance.decorators import finance_rate_limit
from apps.finance.models import (
    DailyReport,
    Expense,
    Payment,
    PaymentMethod,
    Shift,
)
from apps.rental.models import Rental

User = get_user_model()


class FinanceModelTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="finance@example.com",
            password="TestPassword123!",
        )

    def test_payment_method(self):
        method = PaymentMethod.objects.create(
            code=PaymentMethod.Code.CASH,
            name="Cash",
            commission_percent=Decimal("0.00"),
        )
        self.assertEqual(str(method), "Cash")

    def test_shift(self):
        shift = Shift.objects.create(
            cashier=self.user,
            opening_cash=Decimal("5000.00"),
        )
        self.assertEqual(shift.status, Shift.Status.OPEN)
        self.assertIsNone(shift.closed_at)

    def test_payment(self):
        now = timezone.now()

        rental = Rental.objects.create(
            customer=self.user,
            start_at=now,
            end_at=now + timedelta(hours=2),
        )

        method = PaymentMethod.objects.create(
            code=PaymentMethod.Code.KASPI_QR,
            name="Kaspi QR",
        )

        payment = Payment.objects.create(
            rental=rental,
            method=method,
            amount=Decimal("3000.00"),
        )

        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.rental, rental)

    def test_expense(self):
        expense = Expense.objects.create(
            category=Expense.Category.REPAIR,
            amount=Decimal("2500.00"),
            description="Controller repair",
        )

        self.assertEqual(expense.category, Expense.Category.REPAIR)

    def test_daily_report(self):
        report = DailyReport.objects.create(
            date=timezone.localdate(),
            gross_income=Decimal("10000.00"),
            expenses_total=Decimal("2000.00"),
            net_profit=Decimal("8000.00"),
        )

        self.assertEqual(report.net_profit, Decimal("8000.00"))


class FinanceAPITests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="adminfinance@example.com",
            password="TestPassword123!",
            is_staff=True,
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_payment_methods_list(self):
        url = reverse("paymentmethod-list")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_payment_method_create(self):
        url = reverse("paymentmethod-list")

        response = self.client.post(
            url,
            {
                "code": "CASH",
                "name": "Cash",
                "commission_percent": "0.00",
                "requires_reference": False,
                "is_active": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            PaymentMethod.objects.filter(code="CASH").exists()
        )

    def test_payment_methods_requires_staff(self):
        customer = User.objects.create_user(
            email="customer@example.com",
            password="TestPassword123!",
        )
        self.client.force_authenticate(user=customer)

        response = self.client.get(reverse("paymentmethod-list"))
        self.assertEqual(response.status_code, 403)

    def test_expense_negative_amount_rejected(self):
        url = reverse("expense-list")

        response = self.client.post(
            url,
            {
                "category": "REPAIR",
                "amount": "-100.00",
                "paid_from_cash": False,
                "description": "Invalid expense",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

class ShiftCloseTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="shiftclose@example.com",
            password="TestPassword123!",
            is_staff=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_close_shift_success(self):
        shift = Shift.objects.create(
            cashier=self.user,
            opening_cash=Decimal("5000.00"),
        )

        response = self.client.post(
            reverse("shift-close", args=[shift.pk]),
            {"closing": "6000.00"},
            format="json"
        )

        self.assertEqual(response.status_code, 200)
        shift.refresh_from_db()
        self.assertEqual(shift.status, Shift.Status.CLOSED)
        self.assertEqual(shift.closing, Decimal("6000.00"))
        self.assertIsNotNone(shift.closed_at)

    def test_cannot_close_another_cashiers_shift(self):
        another_cashier= User.objects.create_user(
            email="othercashier@example.com",
            password="TestPassword123!",
            is_staff=True,
        )

        shift = Shift.objects.create(
            cashier=another_cashier,
            opening_cash=Decimal("5000.00"),
        )

        response = self.client.post(
            reverse("shift-close", args=[shift.pk]),
            {"closing": "6000.00"},
            format="json"
        )

        self.assertEqual(response.status_code, 403)

        shift.refresh_from_db()
        self.assertEqual(shift.status, Shift.Status.OPEN)
        self.assertIsNone(shift.closed_at)

class PaymentRefundTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="refund@example.com",
            password="TestPassword123!",
            is_staff=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_refund_paid_payment(self):
        now = timezone.now()


        rental = Rental.objects.create(
            customer=self.user,
            start_at=now,
            end_at=now + timedelta(hours=2),
        )

        method = PaymentMethod.objects.create(
            code=PaymentMethod.Code.CASH,
            name="Cash",
        )

        payment = Payment.objects.create(
            rental=rental,
            method=method,
            amount=Decimal("3000.00"),
            status=Payment.Status.PAID,
        )

        response = self.client.post(
            reverse("payment-refund", args=[payment.pk]),
            format="json"
        )

        self.assertEqual(response.status_code, 200)

        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REFUNDED)

    def test_cannot_refund_unpaid_payment(self):
        now = timezone.now()

        rental = Rental.objects.create(
            customer=self.user,
            start_at=now,
            end_at=now + timedelta(hours=2),
        )

        method = PaymentMethod.objects.create(
            code=PaymentMethod.Code.CASH,
            name="Cash",
        )

        payment = Payment.objects.create(
            rental=rental,
            method=method,
            amount=Decimal("3000.00"),
            status=Payment.Status.PENDING,
        )

        response = self.client.post(
            reverse("payment-refund", args=[payment.pk]),
            format="json"
        )

        self.assertEqual(response.status_code, 400)

        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)


@override_settings(CACHES={
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "finance-report-tests",
    }
})
class DailyReportGenerationTests(TestCase):

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            email="report@example.com",
            password="TestPassword123!",
            is_staff=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_generate_daily_report(self):
        now = timezone.now()

        # Create some payments
        rental = Rental.objects.create(
            customer=self.user,
            start_at=now,
            end_at=now + timedelta(hours=2),
        )

        method = PaymentMethod.objects.create(
            code=PaymentMethod.Code.CASH,
            name="Cash",
        )

        Payment.objects.create(
            rental=rental,
            method=method,
            amount=Decimal("10000.00"),
            commission_amount=Decimal("500.00"),
            status=Payment.Status.PAID,
            paid_at=now
        )

        Expense.objects.create(
            category=Expense.Category.REPAIR,
            amount=Decimal("1000.00"),
            description="Repair Controller",
        )

        response = self.client.post(
            reverse("dailyreport-generate"),
            {"date": timezone.localdate().isoformat()},
            format="json"
        )

        self.assertEqual(response.status_code, 200)

        report = DailyReport.objects.get(date=timezone.localdate())

        self.assertEqual(report.gross_income, Decimal("10000.00"))
        self.assertEqual(report.commission_total, Decimal("500.00"))
        self.assertEqual(report.expenses_total, Decimal("1000.00"))
        self.assertEqual(report.net_profit, Decimal("8500.00"))
        self.assertEqual(report.rentals_count, 1)
        self.assertEqual(report.cash_total, Decimal("10000.00"))

    def test_generate_daily_report_twice(self):
        report_date = timezone.localdate()
        url = reverse("dailyreport-generate")

        first_response = self.client.post(
            url,
            {"date": report_date.isoformat()},
            format="json"
        )

        second_response = self.client.post(
            url,
            {"date": report_date.isoformat()},
            format="json"
        )

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)

        self.assertEqual(DailyReport.objects.filter(date=report_date).count(), 1)

class FinanceCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="crud@example.com",
            password="TestPassword123!",
            is_staff=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_create_payment_method(self):
        url = reverse("paymentmethod-list")

        create_response = self.client.post(
            url,
            {
                "code": "CARD",
                "name": "Cash",
                "commission_percent": "0.00",
            },
            format="json",
        )

        self.assertEqual(create_response.status_code, 201)
        method_id = create_response.data["id"]

        detail_url = reverse("paymentmethod-detail", args=[method_id])

        read_response = self.client.get(detail_url)
        self.assertEqual(read_response.status_code, 200)

        update_response = self.client.patch(
            detail_url,
            {"name": "Updated Cash"},
            format="json",
        )
        self.assertEqual(update_response.status_code, 200)

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, 204)

        method = PaymentMethod.objects.get(pk=method_id)
        self.assertIsNotNone(method.deleted_at)

        deleted_response = self.client.get(detail_url)
        self.assertEqual(deleted_response.status_code, 404)

    def test_expense_crud(self):
        create_response = self.client.post(
            reverse("expense-list"),
            {
                "category": "REPAIR",
                "amount": "2500.00",
                "description": "Controller repair",
                "paid_from_cash": True,
            },
            format="json",
        )

        self.assertEqual(create_response.status_code, 201)

        expense_id = create_response.data["id"]
        detail_url = reverse("expense-detail", args=[expense_id])

        read_response = self.client.get(detail_url)
        self.assertEqual(read_response.status_code, 200)

        update_response = self.client.patch(
            detail_url,
            {"amount": "3000.00"},
            format="json",
        )
        self.assertEqual(update_response.status_code, 200)

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, 204)

        expense = Expense.objects.get(pk=expense_id)
        self.assertIsNotNone(expense.deleted_at)

        deleted_response = self.client.get(detail_url)
        self.assertEqual(deleted_response.status_code, 404)


    def test_shift_crud(self):
        create_response = self.client.post(
            reverse("shift-list"),
            {
                "cashier": self.user.pk,
                "opening_cash": "5000.00",
                "status": "OPEN",
            },
            format="json",
        )

        self.assertEqual(create_response.status_code, 201)

        shift_id = create_response.data["id"]
        detail_url = reverse("shift-detail", args=[shift_id])

        read_response = self.client.get(detail_url)
        self.assertEqual(read_response.status_code, 200)

        update_response = self.client.patch(
            detail_url,
            {"opening_cash": "6000.00"},
            format="json",
        )

        self.assertEqual(update_response.status_code, 200)

        shift = Shift.objects.get(pk=shift_id)
        self.assertEqual(shift.opening_cash, Decimal("6000.00"))

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, 204)

        shift.refresh_from_db()
        self.assertIsNotNone(shift.deleted_at)

        deleted_response = self.client.get(detail_url)
        self.assertEqual(deleted_response.status_code, 404)


    def test_payment_crud(self):
        now = timezone.now()

        rental = Rental.objects.create(
            customer=self.user,
            start_at=now,
            end_at=now + timedelta(hours=2),
        )

        method = PaymentMethod.objects.create(
            code=PaymentMethod.Code.CARD,
            name="Bank Card",
        )

        create_response = self.client.post(
            reverse("payment-list"),
            {
                "rental": rental.pk,
                "method": method.pk,
                "amount": "4000.00",
                "status": "PENDING",
            },
            format="json",
        )

        self.assertEqual(
            create_response.status_code, 201,
            create_response.data,
        )

        payment_id = create_response.data["id"]
        detail_url = reverse("payment-detail", args=[payment_id])

        read_response = self.client.get(detail_url)
        self.assertEqual(read_response.status_code, 200)

        update_response = self.client.patch(
            detail_url,
            {"amount": "4500.00"},
            format="json",
        )
        self.assertEqual(update_response.status_code, 200)

        payment = Payment.objects.get(pk=payment_id)
        self.assertEqual(payment.amount, Decimal("4500.00"))

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, 204)

        payment.refresh_from_db()
        self.assertIsNotNone(payment.deleted_at)

        deleted_response = self.client.get(detail_url)
        self.assertEqual(deleted_response.status_code, 404)


    def test_daily_report_crud(self):
        report_date = timezone.localdate()

        create_response = self.client.post(
            reverse("dailyreport-list"),
            {
                "date": report_date.isoformat(),
                "gross_income": "10000.00",
                "expenses_total": "2000.00",
                "net_profit": "8000.00",
            },
            format="json",
        )

        self.assertEqual(create_response.status_code, 201, create_response.data)

        report_id = create_response.data["id"]
        detail_url = reverse("dailyreport-detail", args=[report_id])

        read_response = self.client.get(detail_url)
        self.assertEqual(read_response.status_code, 200)

        update_response = self.client.patch(
            detail_url,
            {"net_profit": "8500.00"},
            format="json",
        )
        self.assertEqual(update_response.status_code, 200)

        report = DailyReport.objects.get(pk=report_id)
        self.assertEqual(report.net_profit, Decimal("8500.00"))

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, 204)

        report.refresh_from_db()
        self.assertIsNotNone(report.deleted_at)

        deleted_response = self.client.get(detail_url)
        self.assertEqual(deleted_response.status_code, 404)

    def test_cannot_update_another_cashiers_shift(self):
        another_cashier = User.objects.create_user(
            email="anothercashier@example.com",
            password="TestPassword123!",
            is_staff=True,
        )

        shift = Shift.objects.create(
            cashier=another_cashier,
            opening_cash=Decimal("5000.00"),
        )

        response = self.client.patch(
            reverse("shift-detail", args=[shift.pk]),
            {"opening_cash": "6000.00"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        shift.refresh_from_db()
        self.assertEqual(shift.opening_cash, Decimal("5000.00"))


@override_settings(CACHES={
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    }
})
class FinanceCacheTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="cachetest@example.com",
            password="TestPassword123!",
            is_staff=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        cache.clear()

    def test_summary_uses_cache(self):
        report_date = timezone.localdate()

        DailyReport.objects.create(
            date=report_date,
            gross_income=Decimal("10000.00"),
            net_profit=Decimal("8000.00"),
        )

        url = reverse("dailyreport-summary")

        first_response = self.client.get(url)
        self.assertEqual(first_response.status_code, 200)

        cached_data = FinanceReportCache.get(report_date)
        self.assertIsNotNone(cached_data)

        with patch(
            "apps.finance.views.DailyReport.objects.filter"
        ) as mocked_filter:
            second_response = self.client.get(url)

            self.assertEqual(second_response.status_code, 200)
            mocked_filter.assert_not_called()

        self.assertEqual(first_response.data, second_response.data)


@override_settings(CACHES={
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "finance-report-tests",
    }
})
class FinanceRateLimitTests(TestCase):

    def setUp(self):
        cache.clear()

        self.user = User.objects.create_user(
            email="ratelimit@example.com",
            password="TestPassword123!",
            is_staff=True,
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_generate_rate_limit(self):
        url = reverse("dailyreport-generate")
        data = {"date": timezone.localdate().isoformat()}

        for _ in range(5):
            response = self.client.post(
                url,
                data,
                format="json"
            )
            self.assertEqual(response.status_code, 200)

        blocked_response = self.client.post(
            url,
            data,
            format="json"
        )

        self.assertEqual(blocked_response.status_code, 429)
        self.assertIn("Retry-After", blocked_response)


    def test_rate_limit_scopes(self):
        for scope in ("user", "ip", "user_or_ip"):
            with self.subTest(scope=scope):
                with patch(
                    "apps.finance.decorators.get_usage",
                    return_value={"should_limit": False}
                ) as mocked_usage:

                    @finance_rate_limit(rate="2/s", scope=scope)
                    def example(view, request):
                        return Response({"ok": True})

                    request = self.client.request().wsgi_request
                    result = example(None, request)

                    self.assertEqual(result.status_code, 200)
                    self.assertEqual(
                        mocked_usage.call_args.kwargs["key"],
                        scope,
                    )


class FinanceCeleryTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="celeryfinance@example.com",
            password="TestPassword123!",
            is_staff=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    @patch("apps.finance.views.generate_daily_report_task.delay")
    def test_generate_async(self, mocked_delay):
        mocked_delay.return_value.id = "test-task-123"

        report_date = timezone.localdate()

        response = self.client.post(
            reverse("dailyreport-generate-async"),
            {"date": report_date.isoformat()},
            format="json"
        )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["status"], "queued")
        self.assertEqual(response.data["task_id"], "test-task-123")
        mocked_delay.assert_called_once_with(report_date.isoformat())

    @patch("apps.finance.views.export_daily_report_task.delay")
    def test_export_async(self, mocked_delay):
        mocked_delay.return_value.id = "export-task-123"

        report_date = timezone.localdate()

        DailyReport.objects.create(
            date=report_date,
            gross_income=Decimal("10000.00"),
            net_profit=Decimal("8000.00"),
        )

        response = self.client.post(
            reverse("dailyreport-export-async"),
            {"date": report_date.isoformat()},
            format="json"
        )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["status"], "queued")
        self.assertEqual(response.data["task_id"], "export-task-123")
        mocked_delay.assert_called_once_with(report_date.isoformat())

    @patch("apps.finance.tasks.generate_daily_report")
    def test_generate_daily_report_task(self, mocked_generate):
        from datetime import timedelta

        from apps.finance.tasks import generate_yesterday_report

        yesterday = timezone.localdate() - timedelta(days=1)

        mocked_generate.return_value.pk = 42
        mocked_generate.return_value.net_profit = Decimal("8500.00")

        result = generate_yesterday_report()

        mocked_generate.assert_called_once_with(yesterday)

        self.assertEqual(result["report_id"], 42)
        self.assertEqual(result["date"], yesterday.isoformat())
        self.assertEqual(result["net_profit"], "8500.00")

@override_settings(CACHES={
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "finance-language-tests",
    }
})
class FinanceLanguageTests(TestCase):

    def setUp(self):
        cache.clear()

        self.user = User.objects.create_user(
            email="language-finance@example.com",
            password="TestPassword123!",
            is_staff=True,
            preferred_language="ru"
        )

        self.client = APIClient()
        self.client.force_login(self.user)

        self.shift = Shift.objects.create(
            cashier=self.user,
            opening_cash=Decimal("5000.00"),
            status=Shift.Status.CLOSED,
        )

    def test_shift_message_in_russian_and_kazakh(self):
        translations = {
            "ru": "Смена уже закрыта",
            "kk": "Ауысым жабылған",
        }

        for language, expected_message in translations.items():
            with self.subTest(language=language):
                self.user.preferred_language = language
                self.user.save(update_fields=["preferred_language"])

                cache.clear()

                response = self.client.post(
                    reverse("shift-close", args=[self.shift.pk]),
                    {"closing": "5000.00"},
                    format="json"
                )

                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.data["detail"],
                    expected_message,
                )