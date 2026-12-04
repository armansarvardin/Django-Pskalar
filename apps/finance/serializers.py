from rest_framework import serializers

from apps.finance.models import (
    DailyReport,
    Expense,
    Payment,
    PaymentMethod,
    Shift,
)


class PaymentMethodSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentMethod
        fields = (
            "id", "code", "name", "commission_percent",
            "requires_reference", "is_active",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "created_at", "updated_at",
        )


class ShiftSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shift
        fields = (
            "id", "cashier", "opened_at", "closed_at",
            "opening_cash", "closing", "status",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "opened_at", "created_at", "updated_at",
        )


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = (
            "id", "rental", "shift", "method", "amount",
            "commission_amount", "status", "external_ref",
            "paid_at", "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "created_at", "updated_at",
        )

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "Payment amount must be positive."
            )
        return value


class ExpenseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Expense
        fields = (
            "id", "shift", "category", "amount",
            "paid_from_cash", "description",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "created_at", "updated_at",
        )

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "Expense amount must be positive."
            )
        return value


class DailyReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = DailyReport
        fields = (
            "id", "date", "rentals_count",
            "gross_income", "cash_total", "kaspi_total",
            "card_total", "commission_total",
            "expenses_total", "net_profit",
            "generated_at", "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "generated_at", "created_at", "updated_at",
        )
