from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.auths.models import ClubUser
from .models import RentalItem


def can_manage_rentals(user):
    return user.is_authenticated and (
        user.is_staff or user.is_superuser or user.role in (ClubUser.UserRole.ADMIN, ClubUser.UserRole.OWNER)
    )


class CatalogPermission(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and (
            request.method in SAFE_METHODS or can_manage_rentals(request.user)
        )


class RentalPermission(BasePermission):
    def has_permission(self, request, view):
        if view.action in ("pickup", "return_console"):
            return can_manage_rentals(request.user)
        return request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        rental = obj.rental if isinstance(obj, RentalItem) else obj
        return can_manage_rentals(request.user) or rental.customer_id == request.user.pk
