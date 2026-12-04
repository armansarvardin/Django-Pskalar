from rest_framework.routers import DefaultRouter

from apps.finance.views import (
    DailyReportViewSet,
    ExpenseViewSet,
    PaymentMethodViewSet,
    PaymentViewSet,
    ShiftViewSet,
)

router = DefaultRouter()

router.register(
    "payment-methods", PaymentMethodViewSet
)
router.register(
    "shifts", ShiftViewSet
)
router.register(
    "payments", PaymentViewSet
)
router.register(
    "expenses", ExpenseViewSet
)
router.register(
    "daily-reports", DailyReportViewSet
)

urlpatterns = router.urls
