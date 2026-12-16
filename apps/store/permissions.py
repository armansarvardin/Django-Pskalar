from typing import Any

from django.utils.translation import gettext_lazy
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request as DRFRequest

from apps.auths.models import ClubUser
from apps.store.models import Sale, SaleItem


# Subtask 1:
def is_store_staff(user: Any) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (
            user.is_staff
            or user.is_superuser
            or user.role in (ClubUser.UserRole.ADMIN, ClubUser.UserRole.OWNER)
        )
    )


class IsStoreStaff(BasePermission):

    message = gettext_lazy("Only store staff can do this.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        return is_store_staff(request.user)


# Subtask 2:
class IsStoreStaffOrReadOnly(BasePermission):

    message = gettext_lazy("Only store staff can change store data.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            return True
        return is_store_staff(request.user)


# Subtask 3:
class IsSaleCustomerOrStoreStaff(BasePermission):

    message = gettext_lazy("This is not your purchase.")

    def has_object_permission(
        self, request: DRFRequest, view: Any, obj: Any
    ) -> bool:
        if is_store_staff(request.user):
            return True

        sale: Sale = obj.sale if isinstance(obj, SaleItem) else obj
        return (
            request.method in SAFE_METHODS
            and sale.customer_id == request.user.id
        )
