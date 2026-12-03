from decimal import Decimal
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from rest_framework.test import APIClient

from apps.finance.models import (
    PaymentMethod,
    Shift,
    Payment,
    Expense,
    DailyReport,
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
