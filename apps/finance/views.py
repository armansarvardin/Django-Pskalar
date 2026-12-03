from rest_framework import viewsets
from rest_framework.permissions import IsAdminUser

from apps.finance.models import (
    PaymentMethod, Shift, Payment, Expense, DailyReport,
)
from apps.finance.serializers import (
    PaymentMethodSerializer,
    ShiftSerializer,
    PaymentSerializer,
    ExpenseSerializer,
    DailyReportSerializer,
)


class PaymentMethodViewSet(viewsets.ModelViewSet):
    queryset = PaymentMethod.objects.filter(
        deleted_at__isnull=True
    )
    serializer_class = PaymentMethodSerializer
    permission_classes = [IsAdminUser]


class ShiftViewSet(viewsets.ModelViewSet):
    queryset = Shift.objects.filter(
        deleted_at__isnull=True
    )
    serializer_class = ShiftSerializer
    permission_classes = [IsAdminUser]


class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.filter(
        deleted_at__isnull=True
    )
    serializer_class = PaymentSerializer
    permission_classes = [IsAdminUser]


class ExpenseViewSet(viewsets.ModelViewSet):
    queryset = Expense.objects.filter(
        deleted_at__isnull=True
    )
    serializer_class = ExpenseSerializer
    permission_classes = [IsAdminUser]


class DailyReportViewSet(viewsets.ModelViewSet):
    queryset = DailyReport.objects.filter(
        deleted_at__isnull=True
    )
    serializer_class = DailyReportSerializer
    permission_classes = [IsAdminUser]
