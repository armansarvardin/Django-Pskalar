from typing import Any

from django.contrib.auth import get_user_model
from django.utils.translation import gettext
from rest_framework.serializers import (
    CharField,
    DecimalField,
    IntegerField,
    ModelSerializer,
    PrimaryKeyRelatedField,
    Serializer,
    SerializerMethodField,
    ValidationError,
)

from apps.store.models import Category, Product, Sale, SaleItem

LANGUAGES = ("en", "ru", "kk")
REQUIRED_TEXT = {"required": True, "allow_null": False, "allow_blank": False}



# Subtask 1: Category: list / detail / create / update
class CategoryBaseSerializer(ModelSerializer):
    class Meta:
        model = Category
        fields = "__all__"


class CategoryListSerializer(CategoryBaseSerializer):
    class Meta(CategoryBaseSerializer.Meta):
        fields = ("id", "name")


class CategoryDetailSerializer(CategoryBaseSerializer):
    class Meta(CategoryBaseSerializer.Meta):
        fields = ("id", "name", "name_en", "name_ru", "name_kk", "created_at", "updated_at")


class CategoryCreateSerializer(CategoryBaseSerializer):
    class Meta(CategoryBaseSerializer.Meta):
        fields = ("name_en", "name_ru", "name_kk")
        extra_kwargs = {f"name_{code}": REQUIRED_TEXT for code in LANGUAGES}

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """A name must be unique among not deleted categories, in every language."""
        for code in LANGUAGES:
            field: str = f"name_{code}"
            if field not in attrs:
                continue  # PATCH without this field

            same_name = Category.objects.filter(deleted_at__isnull=True, **{field: attrs[field]})
            if self.instance is not None:
                same_name = same_name.exclude(pk=self.instance.pk)
            if same_name.exists():
                raise ValidationError({field: [gettext("A category with this name already exists.")]})
        return attrs


class CategoryUpdateSerializer(CategoryCreateSerializer):
    """The same fields and checks as create."""



# Subtask 2: Product: list / detail / create / update / restock
class ProductBaseSerializer(ModelSerializer):
    class Meta:
        model = Product
        fields = "__all__"


class ProductListSerializer(ProductBaseSerializer):
    class Meta(ProductBaseSerializer.Meta):
        fields = ("id", "name", "sku", "category", "price", "stock", "is_active")


class ProductDetailSerializer(ProductBaseSerializer):
    class Meta(ProductBaseSerializer.Meta):
        fields = (
            "id",
            "category",
            "name",
            "name_en",
            "name_ru",
            "name_kk",
            "description",
            "description_en",
            "description_ru",
            "description_kk",
            "sku",
            "price",
            "stock",
            "is_low_stock",
            "is_active",
            "created_at",
            "updated_at",
        )


class ProductCreateSerializer(ProductBaseSerializer):
    category = PrimaryKeyRelatedField(queryset=Category.objects.filter(deleted_at__isnull=True))

    class Meta(ProductBaseSerializer.Meta):
        fields = (
            "category",
            "name_en",
            "name_ru",
            "name_kk",
            "description_en",
            "description_ru",
            "description_kk",
            "sku",
            "price",
            "stock",
            "is_active",
        )
        extra_kwargs = {
            **{f"name_{code}": REQUIRED_TEXT for code in LANGUAGES},
            "price": {"min_value": 0},
        }

    def validate_sku(self, value: str) -> str:
        """SKU must be unique among not deleted products."""
        same_sku = Product.objects.filter(deleted_at__isnull=True, sku=value)
        if self.instance is not None:
            same_sku = same_sku.exclude(pk=self.instance.pk)
        if same_sku.exists():
            raise ValidationError(gettext("A product with this SKU already exists."))
        return value


class ProductUpdateSerializer(ProductCreateSerializer):
    """Like create, but without stock: stock changes only by sales and restock."""

    class Meta(ProductCreateSerializer.Meta):
        fields = (
            "category",
            "name_en",
            "name_ru",
            "name_kk",
            "description_en",
            "description_ru",
            "description_kk",
            "sku",
            "price",
            "is_active",
        )


class ProductRestockSerializer(Serializer):
    """POST /products/<id>/restock  {"quantity": 10}"""

    quantity = IntegerField(min_value=1, max_value=10_000)



# Subtask 3: Sale: list / detail / create / update
class SaleItemListSerializer(ModelSerializer):
    product_name = CharField(source="product.name", read_only=True)
    subtotal = DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = SaleItem
        fields = ("id", "sale", "product", "product_name", "quantity", "unit_price", "subtotal")


class SaleBaseSerializer(ModelSerializer):
    class Meta:
        model = Sale
        fields = "__all__"


class SaleListSerializer(SaleBaseSerializer):
    status_label = CharField(source="get_status_display", read_only=True)
    total = DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta(SaleBaseSerializer.Meta):
        fields = ("id", "cashier", "customer", "status", "status_label", "total", "created_at")


class SaleDetailSerializer(SaleListSerializer):
    items = SerializerMethodField()

    class Meta(SaleListSerializer.Meta):
        fields = (
            "id",
            "cashier",
            "customer",
            "status",
            "status_label",
            "note",
            "items",
            "total",
            "created_at",
            "updated_at",
        )

    def get_items(self, sale: Sale) -> list[dict[str, Any]]:
        """Only items that are not deleted."""
        return SaleItemListSerializer(sale.active_items, many=True).data


class SaleCreateSerializer(SaleBaseSerializer):
    customer = PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(is_active=True, deleted_at__isnull=True),
        required=False,
        allow_null=True,
    )

    class Meta(SaleBaseSerializer.Meta):
        fields = ("customer", "note")


class SaleUpdateSerializer(SaleCreateSerializer):
    """The same fields as create, but only while the sale is open."""

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance.status != Sale.Status.OPEN:
            raise ValidationError(gettext("Only an open sale can be changed."))
        return attrs



# Subtask 4: SaleItem: list / create / update
class SaleItemCreateSerializer(ModelSerializer):
    sale = PrimaryKeyRelatedField(queryset=Sale.objects.filter(deleted_at__isnull=True))
    product = PrimaryKeyRelatedField(queryset=Product.objects.filter(deleted_at__isnull=True))

    class Meta:
        model = SaleItem
        fields = ("sale", "product", "quantity")
        extra_kwargs = {"quantity": {"min_value": 1}}

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        sale: Sale = attrs["sale"]
        product: Product = attrs["product"]

        if sale.status != Sale.Status.OPEN:
            raise ValidationError({"sale": [gettext("Items can be added only to an open sale.")]})
        if not product.is_active:
            raise ValidationError({"product": [gettext("This product is not on sale.")]})
        if sale.items.filter(product=product, deleted_at__isnull=True).exists():
            raise ValidationError(
                {"product": [gettext("This product is already in the sale. Change its quantity instead.")]}
            )
        return attrs


class SaleItemUpdateSerializer(ModelSerializer):
    class Meta:
        model = SaleItem
        fields = ("quantity",)
        extra_kwargs = {"quantity": {"min_value": 1}}

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance.sale.status != Sale.Status.OPEN:
            raise ValidationError(gettext("Items can be changed only in an open sale."))
        return attrs