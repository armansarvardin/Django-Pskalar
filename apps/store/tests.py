from io import StringIO
from typing import Any

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.cache.backends.locmem import LocMemCache
from django.core.management import call_command
from django.db import connection
from django.http import HttpResponse
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.store.models import Category, Product, Sale, SaleItem


class MemoryCache(LocMemCache):
    """Local cache with the one django-redis method that the store uses."""

    def delete_pattern(self, pattern: str) -> None:
        self.clear()


# Tests must never clear the real Redis cache.
TEST_CACHES = {"default": {"BACKEND": "apps.store.tests.MemoryCache"}}


class StoreAdminFormTests(TestCase):
    """Wrong input must show form errors, not a server error."""

    CATEGORY_URL = "/admin/store/category/add/"
    PRODUCT_URL = "/admin/store/product/add/"
    NAMES = {"name_en": "Drinks", "name_ru": "Напитки", "name_kk": "Сусындар"}

    def setUp(self) -> None:
        admin = get_user_model().objects.create_superuser(
            email="store-admin@example.com",
            password="test-password",
        )
        self.client.force_login(admin)

    def get_errors(self, response: HttpResponse) -> dict[str, list[str]]:
        self.assertEqual(response.status_code, 200)
        return response.context["adminform"].form.errors

    def test_empty_category_is_not_saved(self) -> None:
        errors = self.get_errors(self.client.post(self.CATEGORY_URL, {}))
        self.assertEqual(set(errors), set(self.NAMES))
        self.assertFalse(Category.objects.exists())

    def test_duplicate_category_shows_error(self) -> None:
        self.assertEqual(
            self.client.post(self.CATEGORY_URL, self.NAMES).status_code, 302
        )
        errors = self.get_errors(
            self.client.post(self.CATEGORY_URL, self.NAMES)
        )
        self.assertIn("name_en", errors)
        self.assertEqual(Category.objects.count(), 1)

    def test_duplicate_sku_shows_error(self) -> None:
        category = Category.objects.create(**self.NAMES)
        product = {
            **self.NAMES,
            "category": category.pk,
            "sku": "DRK-1",
            "price": "400",
        }
        self.assertEqual(
            self.client.post(self.PRODUCT_URL, product).status_code, 302
        )
        errors = self.get_errors(self.client.post(self.PRODUCT_URL, product))
        self.assertEqual(set(errors), {"sku"})
        self.assertEqual(Product.objects.count(), 1)


@override_settings(CACHES=TEST_CACHES)
class StoreListTests(TestCase):
    """Filters, pages and SQL queries of the list endpoints."""

    @classmethod
    def setUpTestData(cls) -> None:
        call_command("seed_store", sales=30, stdout=StringIO())
        cls.owner = get_user_model().objects.create_superuser(
            email="owner@example.com",
            password="test-password",
        )

    def setUp(self) -> None:
        cache.clear()
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def get(self, path: str, **params: Any) -> Response:
        return self.client.get(f"/api/v1/store/{path}", params)

    def test_filters_return_only_matching_rows(self) -> None:
        sale = Sale.objects.first()
        cases = (
            (
                "categories",
                Category,
                {"search": "drin"},
                {"name_en__icontains": "drin"},
            ),
            (
                "products",
                Product,
                {"price_from": "400", "price_to": "900"},
                {"price__gte": 400, "price__lte": 900},
            ),
            ("sales", Sale, {"status": "OPEN"}, {"status": "OPEN"}),
            ("sale-items", SaleItem, {"sale": sale.pk}, {"sale": sale.pk}),
        )
        for path, model, params, lookups in cases:
            with self.subTest(path=path):
                response = self.get(path, page_size=100, **params)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    {row["id"] for row in response.data["results"]},
                    set(
                        model.objects.filter(**lookups).values_list(
                            "pk", flat=True
                        )
                    ),
                )

    def test_wrong_filter_value_gives_400(self) -> None:
        for path, params in (
            ("products", {"price_from": "cheap"}),
            ("sales", {"status": "nope"}),
            ("sale-items", {"sale": "abc"}),
        ):
            with self.subTest(path=path):
                self.assertEqual(self.get(path, **params).status_code, 400)

    def test_filtered_products_do_not_change_the_cached_page(self) -> None:
        everything = self.get("products").data["count"]
        filtered = self.get("products", search="cola").data["count"]
        self.assertLess(filtered, everything)
        self.assertEqual(self.get("products").data["count"], everything)

    def test_page_size_and_page_numbers(self) -> None:
        data = self.get("products", page_size=2, page=2).data
        self.assertEqual(len(data["results"]), 2)
        self.assertEqual(data["page"], 2)
        self.assertEqual(data["total_pages"], -(-data["count"] // 2))

    def test_queries_do_not_grow_with_rows(self) -> None:
        for path in ("categories", "products", "sales", "sale-items"):
            with self.subTest(path=path):
                counts = []
                for page_size in (1, 100):
                    cache.clear()
                    with CaptureQueriesContext(connection) as queries:
                        self.get(path, page_size=page_size)
                    counts.append(len(queries))
                self.assertEqual(*counts)


@override_settings(CACHES=TEST_CACHES)
class SeedStoreTests(TestCase):
    def test_seeded_sales_never_oversell(self) -> None:
        call_command("seed_store", stock=3, sales=50, stdout=StringIO())

        self.assertTrue(Sale.objects.exists())
        for product in Product.objects.all():
            sold = sum(
                item.quantity
                for item in product.sale_items.exclude(
                    sale__status=Sale.Status.CANCELED
                )
            )
            self.assertEqual(product.stock, 3 - sold)
