from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.finance.models import Shift


class IsFinanceStaff(BasePermission):
    """
    Allows access only to finance staff users.
    """

    message = "You do not have permission to perform this action."

    def has_permission(self, request, view):
        user = request.user

        return bool(
            user
            and user.is_authenticated
            and user.is_staff
        )

    def has_object_permission(self, request, view, obj):
        user = request.user

        if not user.is_authenticated or not user.is_staff:
            return False

        if user.is_superuser:
            return True

        if request.method in SAFE_METHODS:
            return True

        if isinstance(obj, Shift):
            return obj.cashier_id == user.pk

        return True