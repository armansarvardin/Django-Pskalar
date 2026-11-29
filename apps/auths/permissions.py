from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.auths.models import ClubUser


class HasRole(BasePermission):
    allowed_roles: tuple[str, ...] = ()

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        return user.is_superuser or user.role in self.allowed_roles


class IsOwner(HasRole):
    allowed_roles = (ClubUser.UserRole.OWNER,)


class IsAdminOrOwner(HasRole):
    allowed_roles = (ClubUser.UserRole.ADMIN, ClubUser.UserRole.OWNER)
