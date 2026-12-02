from functools import partial

from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import SAFE_METHODS
from rest_framework.response import Response

from . import bookings, serializers
from .decorators import throttle
from .models import Console, ConsolePrice, Rental, RentalItem
from .permissions import CatalogPermission, RentalPermission, can_manage_rentals
from .tasks import send_confirmation, send_receipt


class RentalBaseViewSet(viewsets.ModelViewSet):
    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.method not in SAFE_METHODS:
            return queryset.select_for_update()
        return queryset

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)

    def handle_exception(self, exc):
        if isinstance(exc, Http404):
            # Django's get_object_or_404 includes an untranslated model class name.
            exc = NotFound()
        if isinstance(exc, OperationalError) and "locked" in str(exc).lower():
            return Response(
                {"detail": _("The database is busy. Please retry.")},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if isinstance(exc, IntegrityError):
            return Response(
                {"detail": _("These values conflict with an existing record.")},
                status=status.HTTP_409_CONFLICT,
            )
        return super().handle_exception(exc)


class ConsoleViewSet(RentalBaseViewSet):
    permission_classes = (CatalogPermission,)
    queryset = Console.objects.filter(deleted_at__isnull=True)
    serializer_class = serializers.ConsoleSerializer

    def get_queryset(self):
        prices = ConsolePrice.objects.filter(deleted_at__isnull=True)
        if not can_manage_rentals(self.request.user):
            prices = prices.filter(is_active=True)
        return super().get_queryset().prefetch_related(
            Prefetch("prices", queryset=prices, to_attr="visible_prices")
        )

    def perform_destroy(self, console):
        if console.has_open_rental():
            raise ValidationError(_("This console has an open rental."))
        console.delete()


class ConsolePriceViewSet(RentalBaseViewSet):
    permission_classes = (CatalogPermission,)
    queryset = ConsolePrice.objects.filter(
        deleted_at__isnull=True, console__deleted_at__isnull=True
    )
    serializer_class = serializers.ConsolePriceSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if not can_manage_rentals(self.request.user):
            queryset = queryset.filter(is_active=True)
        if self.action == "list":
            filters = serializers.PriceFilterSerializer(data=self.request.query_params)
            filters.is_valid(raise_exception=True)
            queryset = queryset.filter(**filters.validated_data)
        return queryset


class RentalViewSet(RentalBaseViewSet):
    permission_classes = (RentalPermission,)
    serializer_class = serializers.RentalSerializer

    def get_queryset(self):
        queryset = bookings.visible_rentals(self.request.user)
        if self.request.method in SAFE_METHODS:
            return queryset.prefetch_related("items")
        return queryset.select_for_update()

    def get_serializer_class(self):
        if self.action == "create":
            return serializers.RentalCreateSerializer
        return super().get_serializer_class()

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rental = serializer.save()
        if rental.customer_id:
            transaction.on_commit(partial(send_confirmation.delay, rental.pk))
        return Response(serializers.RentalSerializer(rental).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"], serializer_class=serializers.ReservationSerializer)
    @throttle(rate="3/m", scope="user_or_ip")
    def reserve(self, request):
        return self.create(request)

    def perform_update(self, serializer):
        if serializer.instance.status not in Rental.BLOCKING_STATUSES:
            raise ValidationError(_("A closed rental cannot be edited."))
        serializer.save()

    def perform_destroy(self, rental):
        if rental.status == Rental.Status.ACTIVE:
            raise ValidationError(_("Record the return before deleting an active rental."))
        rental.delete()

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def pickup(self, request, pk=None):
        rental = self.get_object()
        bookings.pick_up(rental)
        return Response(self.get_serializer(rental).data)

    @action(detail=True, methods=["post"], url_path="return")
    @transaction.atomic
    def return_console(self, request, pk=None):
        rental = self.get_object()
        bookings.record_return(rental)
        if rental.customer_id:
            transaction.on_commit(partial(send_receipt.delay, rental.pk))
        return Response(self.get_serializer(rental).data)

    @action(
        detail=False, methods=["get", "patch"], serializer_class=serializers.LanguageSerializer
    )
    def language(self, request):
        if request.method == "PATCH":
            serializer = self.get_serializer(request.user, data=request.data)
            serializer.is_valid(raise_exception=True)
            serializer.save()
        return Response(self.get_serializer(request.user).data)


class RentalItemViewSet(RentalBaseViewSet):
    permission_classes = (RentalPermission,)
    queryset = RentalItem.objects.filter(
        deleted_at__isnull=True, rental__deleted_at__isnull=True
    ).select_related("rental").order_by("pk")
    serializer_class = serializers.RentalItemSerializer

    def get_queryset(self):
        return (
            super().get_queryset().filter(rental__in=bookings.visible_rentals(self.request.user))
        )

    def get_serializer_class(self):
        if self.action == "create":
            return serializers.AddItemSerializer
        return super().get_serializer_class()

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fields = dict(serializer.validated_data)
        rental = get_object_or_404(
            bookings.visible_rentals(request.user).select_for_update(), pk=fields.pop("rental")
        )
        self.check_object_permissions(request, rental)
        bookings.require_pending(rental)
        item = bookings.add_item(rental, **fields)
        bookings.update_deposit(rental)
        return Response(
            serializers.RentalItemSerializer(item).data, status=status.HTTP_201_CREATED
        )

    def perform_update(self, serializer):
        bookings.require_pending(serializer.instance.rental)
        serializer.save()

    def perform_destroy(self, item):
        rental = item.rental
        bookings.require_pending(rental)
        if not rental.items.filter(deleted_at__isnull=True).exclude(pk=item.pk).exists():
            raise ValidationError(_("Delete the reservation to remove its last console."))
        item.delete()
        bookings.update_deposit(rental)
