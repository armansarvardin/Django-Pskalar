
from django.contrib import admin
from unfold.admin import ModelAdmin

from apps.finance.models import (
    DailyReport,
    Expense,
    Payment,
    PaymentMethod,
    Shift,
)


@admin.register(PaymentMethod)
class PaymentMethodAdmin(ModelAdmin):
    list_display = (
        "id", "code", "name",
        "commission_percent", "requires_reference", "is_active",
    )
    list_filter = ("code", "is_active")
    search_fields = ("name",)


@admin.register(Shift)
class ShiftAdmin(ModelAdmin):
    list_display = (
        "id", "cashier", "status",
        "opened_at", "closed_at",
        "opening_cash", "closing",
    )
    list_filter = ("status",)
    ordering = ("-opened_at",)


@admin.register(Payment)
class PaymentAdmin(ModelAdmin):
    list_display = (
        "id", "rental", "method",
        "amount", "status", "paid_at",
    )
    list_filter = ("status", "method")
    search_fields = ("external_ref", "rental__pk")
    ordering = ("-created_at",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(Expense)
class ExpenseAdmin(ModelAdmin):
    list_display = (
        "id", "category", "amount",
        "paid_from_cash", "shift", "created_at",
    )
    list_filter = ("category", "paid_from_cash")
    ordering = ("-created_at",)


@admin.register(DailyReport)
class DailyReportAdmin(ModelAdmin):
    list_display = (
        "id", "date", "rentals_count",
        "gross_income", "expenses_total", "net_profit",
    )
    ordering = ("-date",)
