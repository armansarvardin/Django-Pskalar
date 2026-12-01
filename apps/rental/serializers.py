from datetime import datetime
from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers

from . import bookings
from .models import Console, ConsolePrice, Rental, RentalItem
from .permissions import can_manage_rentals


class CatalogSerializer(serializers.ModelSerializer):
    name = serializers.CharField(read_only=True)

    class Meta:
        extra_kwargs = {
            f"name_{code}": {"required": True, "allow_blank": False, "allow_null": False}
            for code in ("en", "ru", "kk")
        }


class ConsoleSerializer(CatalogSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    prices = serializers.SerializerMethodField()

    def get_prices(self, console):
        # New consoles have no prices; existing ones are prefetched by the view.
        return ConsolePriceSerializer(getattr(console, "visible_prices", []), many=True).data

    class Meta(CatalogSerializer.Meta):
        model = Console
        fields = (
            "id",
            "name",
            "name_en",
            "name_ru",
            "name_kk",
            "platform",
            "serial_number",
            "status",
            "status_label",
            "deposit",
            "gamepads_included",
            "notes",
            "notes_en",
            "notes_ru",
            "notes_kk",
            "prices", "created_at", "updated_at",
        )
        read_only_fields = ("notes",)
        extra_kwargs = {**CatalogSerializer.Meta.extra_kwargs, "deposit": {"min_value": 0}}

    def validate(self, attrs):
        console = self.instance
        if "status" in attrs and attrs["status"] == Console.Status.TAKEN:
            if not console or console.status != Console.Status.TAKEN:
                raise serializers.ValidationError(
                    _("Use the rental endpoint to hand out a console.")
                )
        if console:
            changes_stock = any(
                key in attrs and attrs[key] != getattr(console, key)
                for key in ("deposit", "status")
            )
            if changes_stock and console.has_open_rental():
                raise serializers.ValidationError(_("This console has an open rental."))
        note_fields = ("notes_en", "notes_ru", "notes_kk")
        if any(key in attrs for key in note_fields):
            notes = [attrs.get(key, getattr(console, key, "")) for key in note_fields]
            if any(notes) and not all(notes):
                raise serializers.ValidationError(_("Provide catalog notes in all three languages."))
        return attrs


class ConsolePriceSerializer(CatalogSerializer):
    console = serializers.PrimaryKeyRelatedField(
        queryset=Console.objects.filter(deleted_at__isnull=True)
    )

    class Meta(CatalogSerializer.Meta):
        model = ConsolePrice
        fields = (
            "id",
            "console",
            "name",
            "name_en",
            "name_ru",
            "name_kk",
            "duration_minutes",
            "price",
            "is_active",
            "created_at", "updated_at",
        )

    def validate_console(self, value):
        if self.instance and self.instance.console_id != value.pk:
            raise serializers.ValidationError(_("A tariff cannot be moved to another console."))
        return value


class PriceFilterSerializer(serializers.Serializer):
    console = serializers.IntegerField(min_value=1, required=False)


class RentalItemSerializer(serializers.ModelSerializer):
    subtotal = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)

    class Meta:
        model = RentalItem
        fields = (
            "id",
            "rental",
            "console",
            "pricing",
            "unit_minutes",
            "unit_price",
            "subtotal",
            "condition_notes",
            "condition_notes_en", "condition_notes_ru", "condition_notes_kk",
            "returned_at",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "rental",
            "console",
            "pricing",
            "unit_minutes",
            "unit_price",
            "returned_at",
        )


class RentalSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    items = serializers.SerializerMethodField()
    total_price = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)

    def get_items(self, rental: Rental) -> list[dict[str, Any]]:
        items = [item for item in rental.items.all() if item.deleted_at is None]
        return RentalItemSerializer(items, many=True).data

    class Meta:
        model = Rental
        fields = (
            "id",
            "customer",
            "customer_name", "customer_phone",
            "status",
            "status_label",
            "start_at",
            "end_at",
            "returned_at",
            "delivery_address",
            "deposit_amount",
            "notes",
            "notes_en", "notes_ru", "notes_kk",
            "items",
            "total_price",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "customer",
            "status",
            "start_at",
            "end_at",
            "returned_at",
            "deposit_amount",
        )


class RentalItemInputSerializer(serializers.Serializer):
    console = serializers.PrimaryKeyRelatedField(
        queryset=Console.objects.filter(deleted_at__isnull=True)
    )
    pricing = serializers.PrimaryKeyRelatedField(
        queryset=ConsolePrice.objects.filter(deleted_at__isnull=True, is_active=True)
    )
    condition_notes = serializers.CharField(required=False, allow_blank=True)
    condition_notes_en = serializers.CharField(required=False, allow_blank=True)
    condition_notes_ru = serializers.CharField(required=False, allow_blank=True)
    condition_notes_kk = serializers.CharField(required=False, allow_blank=True)


class AddItemSerializer(RentalItemInputSerializer):
    rental = serializers.IntegerField(min_value=1)


class RentalCreateSerializer(serializers.Serializer):
    end_at = serializers.DateTimeField()
    items = RentalItemInputSerializer(many=True, allow_empty=False)
    delivery_address = serializers.CharField(required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    notes_en = serializers.CharField(required=False, allow_blank=True)
    notes_ru = serializers.CharField(required=False, allow_blank=True)
    notes_kk = serializers.CharField(required=False, allow_blank=True)

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        if request and can_manage_rentals(request.user):
            fields["customer"] = serializers.PrimaryKeyRelatedField(
                queryset=get_user_model().objects.filter(is_active=True, deleted_at__isnull=True),
                required=False, allow_null=True,
            )
            fields["customer_name"] = serializers.CharField(max_length=100, required=False, allow_blank=True)
            fields["customer_phone"] = serializers.CharField(max_length=20, required=False, allow_blank=True)
        return fields

    def validate_end_at(self, value: datetime) -> datetime:
        if value <= timezone.now():
            raise serializers.ValidationError(_("End date must be in the future"))
        return value

    def validate_items(self, value: list[dict[str, Any]]) -> list[dict[str, Any]]:
        console_ids = [item["console"].pk for item in value]
        if len(console_ids) != len(set(console_ids)):
            raise serializers.ValidationError(_("A console can only be included once"))
        for item in value:
            if item["pricing"].console_id != item["console"].pk:
                raise serializers.ValidationError(_("The tariff belongs to another console"))
        return value

    @transaction.atomic
    def create(self, validated_data):
        items = validated_data.pop("items")
        reserved = "start_at" in validated_data
        now = timezone.now()
        start = validated_data.pop("start_at", now)
        if reserved and start < now:
            raise serializers.ValidationError(
                {"start_at": _("Start date must be in the future.")}
            )
        if validated_data["end_at"] <= start:
            raise serializers.ValidationError({"end_at": _("End date must be after start date")})
        walk_in = validated_data.get("customer_name") or validated_data.get("customer_phone")
        customer = validated_data.pop("customer", None if walk_in else self.context["request"].user)
        rental = Rental.objects.create(
            customer=customer,
            start_at=start,
            status=Rental.Status.PENDING if reserved else Rental.Status.ACTIVE,
            **validated_data,
        )
        for item in sorted(items, key=lambda row: row["console"].pk):
            bookings.add_item(rental, **item)
        bookings.update_deposit(rental)
        return rental


class ReservationSerializer(RentalCreateSerializer):
    start_at = serializers.DateTimeField()


class LanguageSerializer(serializers.ModelSerializer):
    class Meta:
        model = get_user_model()
        fields = ("preferred_language",)
        extra_kwargs = {"preferred_language": {"required": True}}

    def update(self, instance, validated_data):
        instance.preferred_language = validated_data["preferred_language"]
        instance.save(update_fields=["preferred_language"])
        return instance
