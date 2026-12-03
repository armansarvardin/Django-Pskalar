from typing import Any

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q, QuerySet
from rest_framework import viewsets
from rest_framework.request import Request
from rest_framework.response import Response
from redis.exceptions import RedisError

from apps.maintenance.models import MaintenanceProfile, MaintenanceTicket
from apps.maintenance.permissions import MaintenanceTicketPermission
from apps.maintenance.profile_permissions import MaintenanceProfilePermission
from apps.maintenance.rate_limiting import RedisUnavailable, rate_limit
from apps.maintenance.serializers import (
    MaintenanceProfileSerializer,
    MaintenanceTicketSerializer,
)
from apps.maintenance.tasks import (
    send_maintenance_assignment_notification,
    send_ticket_created_notification,
)


class MaintenanceProfileViewSet(viewsets.ModelViewSet):
    serializer_class = MaintenanceProfileSerializer
    permission_classes = [MaintenanceProfilePermission]

    @rate_limit(max_requests=30, period='minute', scope='user')
    def list(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().list(request, *args, **kwargs)

    @rate_limit(max_requests=30, period='minute', scope='user')
    def retrieve(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().retrieve(request, *args, **kwargs)

    @rate_limit(max_requests=10, period='minute', scope='user')
    def create(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().create(request, *args, **kwargs)

    @rate_limit(max_requests=10, period='minute', scope='user')
    def update(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().update(request, *args, **kwargs)

    @rate_limit(max_requests=10, period='minute', scope='user')
    def partial_update(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().partial_update(request, *args, **kwargs)

    @rate_limit(max_requests=5, period='minute', scope='user')
    def destroy(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().destroy(request, *args, **kwargs)

    def get_queryset(self) -> QuerySet[MaintenanceProfile]:
        user = self.request.user
        profiles = MaintenanceProfile.objects.select_related('user')
        if (
            user.is_superuser
            or getattr(user, 'role', None) in {'admin', 'owner'}
        ):
            return profiles
        return profiles.filter(user=user)

    def perform_create(self, serializer: MaintenanceProfileSerializer) -> None:
        with transaction.atomic():
            profile = serializer.save(user=self.request.user)
            self._cache_language(profile)

    def perform_update(self, serializer: MaintenanceProfileSerializer) -> None:
        with transaction.atomic():
            profile = serializer.save()
            self._cache_language(profile)

    def perform_destroy(self, instance: MaintenanceProfile) -> None:
        with transaction.atomic():
            try:
                cache.delete(
                    f'maintenance:preferred-language:{instance.user_id}'
                )
            except RedisError as error:
                raise RedisUnavailable() from error
            instance.delete()

    @staticmethod
    def _cache_language(profile: MaintenanceProfile) -> None:
        try:
            cache.set(
                f'maintenance:preferred-language:{profile.user_id}',
                profile.preferred_language,
                timeout=60 * 60 * 24,
            )
        except RedisError as error:
            raise RedisUnavailable() from error


class MaintenanceTicketViewSet(viewsets.ModelViewSet):
    queryset = MaintenanceTicket.objects.filter(deleted_at__isnull=True)
    serializer_class = MaintenanceTicketSerializer
    permission_classes = [MaintenanceTicketPermission]

    def get_queryset(self) -> QuerySet[MaintenanceTicket]:
        user = self.request.user
        tickets = super().get_queryset().select_related(
            'console',
            'reported_by',
            'assigned_to',
        )
        if (
            user.is_superuser
            or getattr(user, 'role', None) in {'admin', 'owner'}
            or user.has_perm('maintenance.view_all_maintenance_tickets')
            or user.has_perm('maintenance.manage_all_maintenance_tickets')
        ):
            return tickets
        return tickets.filter(
            Q(reported_by=user) | Q(assigned_to=user)
        ).distinct()

    @rate_limit(max_requests=30, period='minute', scope='user')
    def list(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().list(request, *args, **kwargs)

    @rate_limit(max_requests=60, period='minute', scope='ip')
    def retrieve(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().retrieve(request, *args, **kwargs)

    @rate_limit(max_requests=5, period='minute', scope='user_or_ip')
    def create(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().create(request, *args, **kwargs)

    @rate_limit(max_requests=20, period='minute', scope='user_or_ip')
    def update(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().update(request, *args, **kwargs)

    @rate_limit(max_requests=20, period='minute', scope='user_or_ip')
    def partial_update(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().partial_update(request, *args, **kwargs)

    @rate_limit(max_requests=10, period='minute', scope='user')
    def destroy(
        self,
        request: Request,
        *args: Any,
        **kwargs: Any,
    ) -> Response:
        return super().destroy(request, *args, **kwargs)

    def perform_update(self, serializer: MaintenanceTicketSerializer) -> None:
        previous_assignee_id = serializer.instance.assigned_to_id
        ticket = serializer.save()
        if (
            ticket.assigned_to_id is not None
            and ticket.assigned_to_id != previous_assignee_id
        ):
            transaction.on_commit(
                lambda: send_maintenance_assignment_notification.delay(
                    ticket.pk
                )
            )

    def perform_create(self, serializer: MaintenanceTicketSerializer) -> None:
        ticket = serializer.save(reported_by=self.request.user)
        transaction.on_commit(
            lambda: send_ticket_created_notification.delay(ticket.pk)
        )
