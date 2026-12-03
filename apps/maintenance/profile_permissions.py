from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.maintenance.models import MaintenanceProfile


class MaintenanceProfilePermission(BasePermission):
    def has_permission(self, request: Request, _view: APIView) -> bool:
        allowed_actions = {
            'list',
            'retrieve',
            'create',
            'update',
            'partial_update',
            'destroy',
        }
        return bool(
            request.user
            and request.user.is_authenticated
            and getattr(_view, 'action', None) in allowed_actions
        )

    def has_object_permission(
        self,
        request: Request,
        _view: APIView,
        obj: MaintenanceProfile,
    ) -> bool:
        user = request.user
        return bool(
            getattr(_view, 'action', None)
            in {'retrieve', 'update', 'partial_update', 'destroy'}
            and (
                user.is_superuser
                or getattr(user, 'role', None) in {'admin', 'owner'}
                or obj.user_id == user.pk
            )
        )
