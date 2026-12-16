from decimal import Decimal

from django.contrib.admin import display, register
from django.db.models import Count, Prefetch, Q, QuerySet
from django.http import HttpRequest
from django.utils.html import format_html
from django.utils.translation import gettext, gettext_lazy
from unfold.admin import ModelAdmin, TabularInline

from apps.store.filters import LowStockFilter
from apps.store.forms import CategoryAdminForm, ProductAdminForm
from apps.store.models import Category, Product, Sale, SaleItem


class StoreBaseAdmin(ModelAdmin):

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: object = None,
    ) -> bool:
        if obj is None:
            return False
        return super().has_delete_permission(request, obj)


@register(Category)
class CategoryAdmin(StoreBaseAdmin):
    form = CategoryAdminForm
    list_display = ("id", "name", "products_count", "created_at")
    list_display_links = ("id", "name")
    search_fields = ("name",)
    readonly_fields = ("created_at", "updated_at", "deleted_at")
    fields = (
        "name_en",
        "name_ru",
        "name_kk",
        "created_at",
        "updated_at",
        "deleted_at",
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet[Category]:
        return (
            super()
            .get_queryset(request)
            .annotate(
                active_products_count=Count(
                    "products", filter=Q(products__deleted_at__isnull=True)
                )
            )
        )

    @display(description=gettext_lazy("Products"))
    def products_count(self, obj: Category) -> int:
        return obj.active_products_count


@register(Product)
class ProductAdmin(StoreBaseAdmin):

    form = ProductAdminForm
    list_display = (
        "id",
        "name",
        "sku",
        "category",
        "price",
        "stock",
        "stock_status",
        "is_active",
    )
    list_display_links = ("id", "name")
    list_editable = ("price", "is_active")
    list_filter = ("category", "is_active", LowStockFilter)
    search_fields = ("name", "=sku")
    search_help_text = gettext_lazy("Search by name or exact SKU")
    list_per_page = 50
    readonly_fields = ("stock", "created_at", "updated_at", "deleted_at")
    fieldsets = (
        (
            gettext_lazy("Product"),
            {"fields": ("category", "name_en", "name_ru", "name_kk", "sku")},
        ),
        (
            gettext_lazy("Description"),
            {"fields": ("description_en", "description_ru", "description_kk")},
        ),
        (
            gettext_lazy("Price and stock"),
            {"fields": ("price", "stock", "is_active")},
        ),
        (
            gettext_lazy("Dates"),
            {
                "fields": ("created_at", "updated_at", "deleted_at"),
                "classes": ("collapse",),
            },
        ),
    )

    @display(description=gettext_lazy("Stock status"))
    def stock_status(self, obj: Product) -> str:
        if obj.is_low_stock:
            return format_html('<b style="color: red;">{}</b>', gettext("Low"))
        return format_html('<b style="color: green;">{}</b>', gettext("OK"))


class SaleItemInline(TabularInline):
    model = SaleItem
    extra = 0
    can_delete = False
    fields = (
        "product",
        "quantity",
        "unit_price",
        "show_subtotal",
        "deleted_at",
    )
    readonly_fields = fields

    def has_add_permission(
        self, request: HttpRequest, obj: object = None
    ) -> bool:
        return False

    @display(description=gettext_lazy("Subtotal"))
    def show_subtotal(self, obj: SaleItem) -> Decimal | str:
        if obj.unit_price is None:
            return "-"
        return obj.subtotal


@register(Sale)
class SaleAdmin(StoreBaseAdmin):

    list_display = (
        "id",
        "created_at",
        "cashier",
        "customer",
        "items_count",
        "show_total",
        "status",
    )
    list_display_links = ("id", "created_at")
    list_filter = ("status",)
    search_fields = ("=id", "note")
    date_hierarchy = "created_at"
    inlines = (SaleItemInline,)
    readonly_fields = (
        "status",
        "show_total",
        "created_at",
        "updated_at",
        "deleted_at",
    )
    fieldsets = (
        (
            gettext_lazy("Sale"),
            {
                "fields": (
                    "cashier",
                    "customer",
                    "status",
                    "show_total",
                    "note",
                )
            },
        ),
        (
            gettext_lazy("Dates"),
            {
                "fields": ("created_at", "updated_at", "deleted_at"),
                "classes": ("collapse",),
            },
        ),
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet[Sale]:
        items = SaleItem.objects.select_related("product")
        return (
            super()
            .get_queryset(request)
            .select_related("cashier", "customer")
            .prefetch_related(Prefetch("items", queryset=items))
        )

    @display(description=gettext_lazy("Items"))
    def items_count(self, obj: Sale) -> int:
        return len(obj.active_items)

    @display(description=gettext_lazy("Total"))
    def show_total(self, obj: Sale) -> Decimal | str:
        if obj.pk is None:
            return "-"
        return obj.total
