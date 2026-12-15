from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import TestCase

from apps.store.models import Category, Product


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
        self.assertEqual(self.client.post(self.CATEGORY_URL, self.NAMES).status_code, 302)
        errors = self.get_errors(self.client.post(self.CATEGORY_URL, self.NAMES))
        self.assertIn("name_en", errors)
        self.assertEqual(Category.objects.count(), 1)

    def test_duplicate_sku_shows_error(self) -> None:
        category = Category.objects.create(**self.NAMES)
        product = {**self.NAMES, "category": category.pk, "sku": "DRK-1", "price": "400"}
        self.assertEqual(self.client.post(self.PRODUCT_URL, product).status_code, 302)
        errors = self.get_errors(self.client.post(self.PRODUCT_URL, product))
        self.assertEqual(set(errors), {"sku"})
        self.assertEqual(Product.objects.count(), 1)
