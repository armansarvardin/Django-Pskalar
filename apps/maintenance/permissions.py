from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.maintenance.models import MaintenanceTicket


class MaintenanceTicketPermission(BasePermission):
    manager_roles = {'admin', 'owner'}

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
        obj: MaintenanceTicket,
    ) -> bool:
        user = request.user
        action = getattr(_view, 'action', None)
        if action not in {
            'list',
            'retrieve',
            'update',
            'partial_update',
            'destroy',
        }:
            return False

        is_manager = (
            user.is_superuser
            or getattr(user, 'role', None) in self.manager_roles
            or user.has_perm('maintenance.manage_all_maintenance_tickets')
        )
        if is_manager:
            return True

        if request.method in SAFE_METHODS:
            return (
                user.has_perm('maintenance.view_all_maintenance_tickets')
                or obj.reported_by_id == user.pk
                or obj.assigned_to_id == user.pk
            )

        if request.method in {'PUT', 'PATCH'}:
            if (
                'assigned_to' in request.data
                and not user.has_perm('maintenance.assign_maintenance_tickets')
            ):
                return False
            if (
                request.data.get('status') in {
                    MaintenanceTicket.Status.COMPLETED,
                    MaintenanceTicket.Status.CANCELED,
                }
                and not user.has_perm('maintenance.close_maintenance_tickets')
            ):
                return False
            return (
                obj.assigned_to_id == user.pk
                or user.has_perm('maintenance.change_maintenanceticket')
            )

        if request.method == 'DELETE':
            return user.has_perm('maintenance.delete_maintenanceticket')

        return False
