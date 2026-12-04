from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from apps.finance.cache import FinanceReportCache
from apps.finance.decorators import finance_rate_limit
from apps.finance.models import (
    DailyReport,
    Expense,
    Payment,
    PaymentMethod,
    Shift,
)
from apps.finance.permissions import IsFinanceStaff
from apps.finance.serializers import (
    DailyReportSerializer,
    ExpenseSerializer,
    PaymentMethodSerializer,
    PaymentSerializer,
    ShiftSerializer,
)
from apps.finance.services import generate_daily_report
from apps.finance.tasks import (
    export_daily_report_task,
)
from apps.finance.tasks import (
    generate_daily_report as generate_daily_report_task,
)


class PaymentMethodViewSet(viewsets.ModelViewSet):
    queryset = PaymentMethod.objects.filter(
        deleted_at__isnull=True
    ).order_by("id")
    serializer_class = PaymentMethodSerializer
    permission_classes = [IsFinanceStaff]


class ShiftViewSet(viewsets.ModelViewSet):
    queryset = Shift.objects.filter(
        deleted_at__isnull=True
    )
    serializer_class = ShiftSerializer
    permission_classes = [IsFinanceStaff]
    @action(detail=True, methods=['post'])
    def close(self, request, pk=None):
        try:
            closing = Decimal(str(request.data["closing"]))
        except (KeyError, ValueError, TypeError, ArithmeticError):
            return Response(
                {"detail": "Invalid closing amount"},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not closing.is_finite() or closing < 0 or closing.as_tuple().exponent < -2:
            return Response(
                {"detail": "Closing amount must be a non-negative finite number wih 2 decimal places"},
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            shift = self.get_queryset().select_for_update().get(pk=pk)
            self.check_object_permissions(request, shift)

            if shift.status == Shift.Status.CLOSED:
                return Response(
                    {"detail": _("Shift is already closed")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            shift.closing = closing
            shift.closed_at = timezone.now()
            shift.status = Shift.Status.CLOSED
            shift.save()

        return Response(self.get_serializer(shift).data)

class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.filter(
        deleted_at__isnull=True
    )
    serializer_class = PaymentSerializer
    permission_classes = [IsFinanceStaff]
    @action(detail=True, methods=['post'])
    def refund(self, request, pk=None):
        with transaction.atomic():
            payment = self.get_queryset().select_for_update().get(pk=pk)
            self.check_object_permissions(request, payment)

            if payment.status != Payment.Status.PAID:
                return Response(
                    {"detail": _("Only paid payments can be refunded")},
                    status=status.HTTP_400_BAD_REQUEST
                )

            payment.status = Payment.Status.REFUNDED
            payment.save(update_fields=["status", "updated_at"])

        return Response(self.get_serializer(payment).data)


class ExpenseViewSet(viewsets.ModelViewSet):
    queryset = Expense.objects.filter(
        deleted_at__isnull=True
    )
    serializer_class = ExpenseSerializer
    permission_classes = [IsFinanceStaff]


class DailyReportViewSet(viewsets.ModelViewSet):
    queryset = DailyReport.objects.filter(
        deleted_at__isnull=True
    )
    serializer_class = DailyReportSerializer
    permission_classes = [IsFinanceStaff]

    def perform_update(self, serializer):
        old_date = serializer.instance.date

        report = serializer.save()

        FinanceReportCache.invalidate(old_date)
        FinanceReportCache.invalidate(report.date)

    def perform_destroy(self, instance):
        report_date = instance.date
        instance.delete()
        FinanceReportCache.invalidate(report_date)

    def perform_create(self, serializer):
        report = serializer.save()
        FinanceReportCache.invalidate(report.date)

    @action(detail=False, methods=['post'], url_path='generate')
    @finance_rate_limit(rate="5/m", scope="user_or_ip")
    def generate(self, request):
        report_date = request.data.get("date")

        if report_date:
            try:
                report_date = date.fromisoformat(report_date)
            except (ValueError, TypeError):
                return Response(
                    {"detail": "Invalid date format. Use YYYY-MM-DD."},
                    status=status.HTTP_400_BAD_REQUEST
                )
        else:
            report_date = timezone.localdate()

        report = generate_daily_report(report_date)
        data = self.get_serializer(report).data

        FinanceReportCache.invalidate(report_date)
        FinanceReportCache.set(report_date, data)

        return Response(data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='summary')
    def summary(self, request):
        report_date = timezone.localdate()

        cached_data = FinanceReportCache.get(report_date)

        if cached_data is not None:
            return Response(cached_data)

        report = DailyReport.objects.filter(
            date=report_date,
            deleted_at__isnull=True
        ).first()

        if report is None:
            return Response(
                {"detail": "No report found for today."},
                status=status.HTTP_404_NOT_FOUND
            )

        data = self.get_serializer(report).data
        FinanceReportCache.set(report_date, data)

        return Response(data)

    @action(detail=False, methods=['post'], url_path='generate-async')
    def generate_async(self, request):
        report_date = request.data.get("date")

        if report_date:
            try:
                report_date = date.fromisoformat(report_date)
            except (ValueError, TypeError):
                return Response(
                    {"detail": _("Invalid date format. Use YYYY-MM-DD.")},
                    status=status.HTTP_400_BAD_REQUEST
                )
        else:
            report_date = timezone.localdate()

        task = generate_daily_report_task.delay(
            report_date.isoformat()
        )

        return Response(
            {
                "task_id": task.id,
                "status": "queued",
            },
            status=status.HTTP_202_ACCEPTED
        )


    @action(detail=False, methods=['post'], url_path='export-async')
    def export_async(self, request):
        report_date = request.data.get("date")

        if not isinstance(report_date, str):
            return Response(
                {"detail": "Date must be a string in YYYY-MM-DD format."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            report_date = date.fromisoformat(report_date)
        except ValueError:
            return Response(
                {"detail": "Invalid date format. Use YYYY-MM-DD."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not DailyReport.objects.filter(
            date=report_date,
            deleted_at__isnull=True
        ).exists():
            return Response(
                {"detail": "No report found for date."},
                status=status.HTTP_404_NOT_FOUND
            )

        task = export_daily_report_task.delay(
            report_date.isoformat()
        )

        return Response(
            {
                "task_id": task.id,
                "status": "queued",
            },
            status=status.HTTP_202_ACCEPTED
        )