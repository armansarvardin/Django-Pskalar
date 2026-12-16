from typing import Any, Optional

from django.db import transaction
from django.db.models import QuerySet
from django.utils.translation import get_language, gettext, gettext_lazy
from rest_framework.decorators import action
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
)
from rest_framework.viewsets import ViewSet

from apps.abstracts.filters import get_query_filters
from apps.store.caches import (
    LowStockAlertCacheAccessor,
    ProductListCacheAccessor,
)
from apps.store.decorators import (
    find_queryset_object_by_query_pk,
    throttle,
    validate_serializer_data,
)
from apps.store.mixins import DRFResponseMixin
from apps.store.tasks import notify_low_stock, send_sale_receipt
from apps.store.models import Category, Product, Sale, SaleItem
from apps.store.paginators import (
    StoreCursorPagination,
    StorePageNumberPagination,
)
from apps.store.permissions import (
    IsSaleCustomerOrStoreStaff,
    IsStoreStaff,
    IsStoreStaffOrReadOnly,
    is_store_staff,
)
from apps.store.serializers import (
    CategoryCreateSerializer,
    CategoryDetailSerializer,
    CategoryFilterSerializer,
    CategoryListSerializer,
    CategoryUpdateSerializer,
    ProductCreateSerializer,
    ProductDetailSerializer,
    ProductFilterSerializer,
    ProductListSerializer,
    ProductRestockSerializer,
    ProductUpdateSerializer,
    SaleCreateSerializer,
    SaleDetailSerializer,
    SaleFilterSerializer,
    SaleItemCreateSerializer,
    SaleItemFilterSerializer,
    SaleItemListSerializer,
    SaleItemUpdateSerializer,
    SaleListSerializer,
    SaleUpdateSerializer,
)


def change_stock(product_id: int, amount: int) -> Optional[Product]:
    """
    Add (amount > 0) or take (amount < 0) items of a product.
    Call it only inside transaction.atomic().
    Returns None if there isn't enough stock to take.
    """
    product: Product = Product.objects.select_for_update().get(pk=product_id)
    if product.stock + amount < 0:
        return None

    product.stock += amount
    product.save(update_fields=("stock", "updated_at"))
    return product


# Subtask 1: CRUD for Category (can't delete while it has products)
class CategoryViewSet(DRFResponseMixin, ViewSet):
    """
    /api/v1/store/categories
    Every logged-in user can read. Only store staff can change.
    """

    permission_classes = (IsStoreStaffOrReadOnly,)
    queryset = Category.objects.filter(deleted_at__isnull=True)

    def list(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """GET /categories"""
        filters = get_query_filters(request, CategoryFilterSerializer)
        return self.get_drf_response(
            request=request,
            data=self.queryset.filter(**filters).order_by("id"),
            serializer_class=CategoryListSerializer,
            many=True,
            paginator=StorePageNumberPagination(),
        )

    @validate_serializer_data(serializer_class=CategoryCreateSerializer)
    def create(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """POST /categories"""
        category: Category = kwargs["serializer"].save()
        return self.get_drf_response(
            request=request,
            data=category,
            serializer_class=CategoryDetailSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Category")
    )
    def retrieve(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """GET /categories/<id>"""
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=CategoryDetailSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Category")
    )
    @validate_serializer_data(serializer_class=CategoryUpdateSerializer)
    def update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """PUT /categories/<id> (all fields) and PATCH (some fields)"""
        category: Category = kwargs["serializer"].save()
        return self.get_drf_response(
            request=request,
            data=category,
            serializer_class=CategoryDetailSerializer,
        )

    def partial_update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """PATCH /categories/<id>"""
        return self.update(request, *args, **kwargs)

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Category")
    )
    def destroy(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """DELETE /categories/<id> (soft delete)"""
        category: Category = kwargs["object"]

        if category.products.filter(deleted_at__isnull=True).exists():
            return DRFResponse(
                data={
                    "detail": gettext(
                        "This category still has products. "
                        "Move or delete them first."
                    )
                },
                status=HTTP_400_BAD_REQUEST,
            )

        category.delete()
        return DRFResponse(status=HTTP_204_NO_CONTENT)


# Subtasks 2-4: CRUD for Product (with list cache) + low-stock + restock
class ProductViewSet(DRFResponseMixin, ViewSet):
    """
    /api/v1/store/products
    Staff see every product. Customers see only products that are on sale.
    """

    permission_classes = (IsStoreStaffOrReadOnly,)
    queryset = Product.objects.filter(deleted_at__isnull=True)

    def get_visible_products(self, request: DRFRequest) -> QuerySet[Product]:
        """Staff:

        every product. Customer: only active products in active categories.
        """
        if is_store_staff(request.user):
            return self.queryset
        return self.queryset.filter(
            is_active=True, category__deleted_at__isnull=True
        )

    def list(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """GET /products (one page, cached in Redis unless it is filtered)"""
        filters = get_query_filters(request, ProductFilterSerializer)
        key: str = ProductListCacheAccessor.make_key(
            is_staff=is_store_staff(request.user),
            language=get_language(),
            page=request.query_params.get("page", "1"),
            page_size=request.query_params.get(
                "page_size", str(StorePageNumberPagination.page_size)
            ),
        )

        cached_data = None if filters else ProductListCacheAccessor.get(key)
        if cached_data is not None:
            return DRFResponse(data=cached_data, status=HTTP_200_OK)

        response: DRFResponse = self.get_drf_response(
            request=request,
            data=self.get_visible_products(request)
            .filter(**filters)
            .order_by("id"),
            serializer_class=ProductListSerializer,
            many=True,
            paginator=StorePageNumberPagination(),
        )
        if not filters:
            ProductListCacheAccessor.set(key, response.data)
        return response

    @validate_serializer_data(serializer_class=ProductCreateSerializer)
    def create(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """POST /products"""
        product: Product = kwargs["serializer"].save()
        return self.get_drf_response(
            request=request,
            data=product,
            serializer_class=ProductDetailSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Product")
    )
    def retrieve(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """GET /products/<id>"""
        product: Product = kwargs["object"]

        if not product.is_active and not is_store_staff(request.user):
            return DRFResponse(
                data={"detail": gettext("This product is not on sale.")},
                status=HTTP_404_NOT_FOUND,
            )

        return self.get_drf_response(
            request=request,
            data=product,
            serializer_class=ProductDetailSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Product")
    )
    @validate_serializer_data(serializer_class=ProductUpdateSerializer)
    def update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """PUT /products/<id> and PATCH (stock can't be changed here)"""
        product: Product = kwargs["serializer"].save()
        return self.get_drf_response(
            request=request,
            data=product,
            serializer_class=ProductDetailSerializer,
        )

    def partial_update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """PATCH /products/<id>"""
        return self.update(request, *args, **kwargs)

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Product")
    )
    def destroy(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """DELETE /products/<id> (soft delete)"""
        kwargs["object"].delete()
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    # Subtask 3: GET /products/low-stock
    @action(
        detail=False,
        methods=("GET",),
        url_path="low-stock",
        permission_classes=(IsStoreStaff,),
    )
    def low_stock(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """GET /products/low-stock:

        products to restock, the lowest stock first
        """
        filters = get_query_filters(request, ProductFilterSerializer)
        products = (
            self.queryset.filter(
                is_active=True,
                stock__lte=Product.LOW_STOCK_LIMIT,
            )
            .filter(**filters)
            .order_by("stock", "id")
        )

        return self.get_drf_response(
            request=request,
            data=products,
            serializer_class=ProductListSerializer,
            many=True,
            paginator=StorePageNumberPagination(),
        )

    # Subtask 4: POST /products/<id>/restock
    @action(
        detail=True,
        methods=("POST",),
        url_path="restock",
        permission_classes=(IsStoreStaff,),
    )
    @throttle(rate="10/m", scope="user_or_ip")
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Product")
    )
    @validate_serializer_data(serializer_class=ProductRestockSerializer)
    def restock(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """POST /products/<id>/restock  {"quantity": 10}"""
        quantity: int = kwargs["validated_data"]["quantity"]

        with transaction.atomic():
            product: Product = Product.objects.select_for_update().get(
                pk=kwargs["object"].pk
            )
            product.stock += quantity
            product.save(update_fields=("stock", "updated_at"))

        if not product.is_low_stock:
            LowStockAlertCacheAccessor.delete(product.id)

        return self.get_drf_response(
            request=request,
            data=product,
            serializer_class=ProductDetailSerializer,
        )


# ---------------------------------------------------------------
# Subtasks 1, 3, 4: CRUD for Sale + complete + cancel
#
class SaleViewSet(DRFResponseMixin, ViewSet):
    """
    /api/v1/store/sales
    Staff work with every sale. A customer can only read their own sales.
    """

    permission_classes = (IsStoreStaffOrReadOnly, IsSaleCustomerOrStoreStaff)
    queryset = Sale.objects.filter(deleted_at__isnull=True).prefetch_related(
        "items__product"
    )

    def list(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """GET /sales (newest first, cursor pages)"""
        filters = get_query_filters(request, SaleFilterSerializer)
        sales = self.queryset.filter(**filters)
        if not is_store_staff(request.user):
            sales = sales.filter(customer=request.user)

        return self.get_drf_response(
            request=request,
            data=sales,
            serializer_class=SaleListSerializer,
            many=True,
            paginator=StoreCursorPagination(),
        )

    @validate_serializer_data(serializer_class=SaleCreateSerializer)
    def create(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """POST /sales  {"customer": 3, "note": "..."}  -> a new OPEN sale"""
        sale: Sale = kwargs["serializer"].save(cashier=request.user)
        return self.get_drf_response(
            request=request,
            data=sale,
            serializer_class=SaleDetailSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Sale")
    )
    def retrieve(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """GET /sales/<id>"""
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=SaleDetailSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Sale")
    )
    @validate_serializer_data(serializer_class=SaleUpdateSerializer)
    def update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """PUT/PATCH /sales/<id> (the serializer allows only OPEN sales)"""
        sale: Sale = kwargs["serializer"].save()
        return self.get_drf_response(
            request=request,
            data=sale,
            serializer_class=SaleDetailSerializer,
        )

    def partial_update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """PATCH /sales/<id>"""
        return self.update(request, *args, **kwargs)

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Sale")
    )
    def destroy(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """DELETE /sales/<id>: only a canceled sale or an empty open sale"""
        sale: Sale = kwargs["object"]

        if sale.status == Sale.Status.COMPLETED or (
            sale.status == Sale.Status.OPEN and sale.active_items
        ):
            return DRFResponse(
                data={
                    "detail": gettext(
                        "Only a canceled sale or "
                        "an empty open sale can be deleted."
                    )
                },
                status=HTTP_400_BAD_REQUEST,
            )

        sale.delete()
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    # Subtask 3: POST /sales/<id>/complete
    @action(detail=True, methods=("POST",), url_path="complete")
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Sale")
    )
    def complete(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """OPEN -> COMPLETED"""
        sale: Sale = kwargs["object"]

        if sale.status != Sale.Status.OPEN:
            return DRFResponse(
                data={
                    "detail": gettext("Only an open sale can be completed.")
                },
                status=HTTP_400_BAD_REQUEST,
            )
        if not sale.active_items:
            return DRFResponse(
                data={
                    "detail": gettext(
                        "Add at least one item before completing the sale."
                    )
                },
                status=HTTP_400_BAD_REQUEST,
            )

        sale.status = Sale.Status.COMPLETED
        sale.save(update_fields=("status", "updated_at"))
        if sale.customer_id is not None:
            transaction.on_commit(lambda: send_sale_receipt.delay(sale.pk))

        return self.get_drf_response(
            request=request,
            data=sale,
            serializer_class=SaleDetailSerializer,
        )

    # Subtask 4: POST /sales/<id>/cancel
    @action(detail=True, methods=("POST",), url_path="cancel")
    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Sale")
    )
    def cancel(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """OPEN or COMPLETED -> CANCELED, all items go back to stock"""
        sale: Sale = kwargs["object"]

        if sale.status == Sale.Status.CANCELED:
            return DRFResponse(
                data={"detail": gettext("This sale is already canceled.")},
                status=HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            for item in sale.active_items:
                change_stock(item.product_id, item.quantity)
            sale.status = Sale.Status.CANCELED
            sale.save(update_fields=("status", "updated_at"))

        return self.get_drf_response(
            request=request,
            data=sale,
            serializer_class=SaleDetailSerializer,
        )


# Subtask 2: CRUD for SaleItem
class SaleItemViewSet(DRFResponseMixin, ViewSet):
    """
    /api/v1/store/sale-items
    Every change of an item changes the product stock.
    """

    permission_classes = (IsStoreStaffOrReadOnly, IsSaleCustomerOrStoreStaff)
    queryset = SaleItem.objects.filter(
        deleted_at__isnull=True,
        sale__deleted_at__isnull=True,
    ).select_related("product", "sale")

    def list(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """GET /sale-items, or GET /sale-items?sale=5 for one sale"""
        filters = get_query_filters(request, SaleItemFilterSerializer)
        items = self.queryset.filter(**filters)
        if not is_store_staff(request.user):
            items = items.filter(sale__customer=request.user)

        return self.get_drf_response(
            request=request,
            data=items.order_by("id"),
            serializer_class=SaleItemListSerializer,
            many=True,
            paginator=StorePageNumberPagination(),
        )

    @throttle(rate="5/s", scope="user")
    @validate_serializer_data(serializer_class=SaleItemCreateSerializer)
    def create(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """POST /sale-items  {"sale": 1, "product": 2, "quantity": 3}"""
        sale: Sale = kwargs["validated_data"]["sale"]
        product: Product = kwargs["validated_data"]["product"]
        quantity: int = kwargs["validated_data"]["quantity"]

        with transaction.atomic():
            product = change_stock(product.id, -quantity)
            if product is None:
                return DRFResponse(
                    data={
                        "quantity": [
                            gettext("Not enough of this product in stock.")
                        ]
                    },
                    status=HTTP_400_BAD_REQUEST,
                )
            item: SaleItem = SaleItem.objects.create(
                sale=sale,
                product=product,
                quantity=quantity,
                unit_price=product.price,
            )
        if product.is_low_stock:
            transaction.on_commit(lambda: notify_low_stock.delay(product.pk))

        return self.get_drf_response(
            request=request,
            data=item,
            serializer_class=SaleItemListSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Sale item")
    )
    def retrieve(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """GET /sale-items/<id>"""
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=SaleItemListSerializer,
        )

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Sale item")
    )
    @validate_serializer_data(serializer_class=SaleItemUpdateSerializer)
    def update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """PUT/PATCH /sale-items/<id>  {"quantity": 5}"""
        item: SaleItem = kwargs["object"]
        new_quantity: int = kwargs["validated_data"].get(
            "quantity", item.quantity
        )
        difference: int = (
            new_quantity - item.quantity
        )  # +2 = sell 2 more, -2 = 2 back

        with transaction.atomic():
            product = change_stock(item.product_id, -difference)
            if product is None:
                return DRFResponse(
                    data={
                        "quantity": [
                            gettext("Not enough of this product in stock.")
                        ]
                    },
                    status=HTTP_400_BAD_REQUEST,
                )
            item.quantity = new_quantity
            item.save(update_fields=("quantity", "updated_at"))

        if product.is_low_stock:
            transaction.on_commit(lambda: notify_low_stock.delay(product.pk))

        return self.get_drf_response(
            request=request,
            data=item,
            serializer_class=SaleItemListSerializer,
        )

    def partial_update(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """PATCH /sale-items/<id>"""
        return self.update(request, *args, **kwargs)

    @find_queryset_object_by_query_pk(
        queryset=queryset, entity_name=gettext_lazy("Sale item")
    )
    def destroy(
        self, request: DRFRequest, *args: Any, **kwargs: Any
    ) -> DRFResponse:
        """DELETE /sale-items/<id>:

        only in an OPEN sale, the items go back to stock
        """
        item: SaleItem = kwargs["object"]

        if item.sale.status != Sale.Status.OPEN:
            return DRFResponse(
                data={
                    "detail": gettext(
                        "Items can be removed only from an open sale."
                    )
                },
                status=HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            change_stock(item.product_id, item.quantity)
            item.delete()

        return DRFResponse(status=HTTP_204_NO_CONTENT)
