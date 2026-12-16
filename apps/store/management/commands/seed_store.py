import random
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from django.core.management.base import (
    BaseCommand,
    CommandError,
    CommandParser,
)
from django.db import transaction
from django.utils import timezone

from apps.auths.models import ClubUser
from apps.store.caches import ProductListCacheAccessor
from apps.store.models import Category, Product, Sale, SaleItem


class Command(BaseCommand):
    """Fill the store with test products (en, ru, kk) and sales."""

    help = "Create test categories, products and sales for the store."

    # (category en, ru, kk) -> [(product en, ru, kk, sku, price)]
    CATALOG: dict[
        tuple[str, str, str], list[tuple[str, str, str, str, str]]
    ] = {
        ("Drinks", "Напитки", "Сусындар"): [
            (
                "Coca-Cola 0.5 L",
                "Кока-Кола 0,5 л",
                "Кока-Кола 0,5 л",
                "DRK-COLA-05",
                "400.00",
            ),
            (
                "Fanta 0.5 L",
                "Фанта 0,5 л",
                "Фанта 0,5 л",
                "DRK-FANTA-05",
                "400.00",
            ),
            (
                "Water 0.5 L",
                "Вода 0,5 л",
                "Су 0,5 л",
                "DRK-WATER-05",
                "250.00",
            ),
            (
                "Red Bull 0.25 L",
                "Ред Булл 0,25 л",
                "Ред Булл 0,25 л",
                "DRK-REDBULL-025",
                "900.00",
            ),
        ],
        ("Snacks", "Закуски", "Тағамдар"): [
            (
                "Lays Classic",
                "Лейс Классические",
                "Лейс Классикалық",
                "SNK-LAYS-01",
                "600.00",
            ),
            (
                "Pringles Original",
                "Принглс Оригинальные",
                "Принглс Түпнұсқа",
                "SNK-PRINGLES-01",
                "1200.00",
            ),
            ("Snickers", "Сникерс", "Сникерс", "SNK-SNICKERS-01", "450.00"),
        ],
        ("Accessories", "Аксессуары", "Аксессуарлар"): [
            (
                "DualSense Controller",
                "Геймпад DualSense",
                "DualSense геймпады",
                "ACC-DUALSENSE",
                "35000.00",
            ),
            (
                "Controller Charging Station",
                "Зарядная станция для геймпадов",
                "Геймпадқа арналған зарядтау станциясы",
                "ACC-CHARGER",
                "15000.00",
            ),
        ],
    }

    CASHIER_EMAIL = "cashier@example.com"
    STATUS_WEIGHTS: dict[str, int] = {
        Sale.Status.COMPLETED: 6,
        Sale.Status.OPEN: 2,
        Sale.Status.CANCELED: 2,
    }
    MAX_ITEMS = 3
    MAX_QUANTITY = 2
    WALKIN_RATE = 0.3

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--stock",
            type=int,
            default=20,
            help="Starting stock for every new product (default: 20)",
        )
        parser.add_argument(
            "--sales",
            type=int,
            default=10,
            help="How many new sales to create on each run (default: 10)",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        """Command entry point."""
        stock: int = options["stock"]
        if stock < 0:
            raise CommandError("--stock can't be negative")
        sales_count: int = options["sales"]
        if sales_count < 0:
            raise CommandError("--sales can't be negative")

        with transaction.atomic():
            categories: dict[str, Category] = self.__get_categories()
            products: list[Product] = self.__create_products(categories, stock)
            sales: list[Sale] = self.__create_sales(sales_count)

        if products or sales:
            # bulk_create and bulk_update send no signals.
            ProductListCacheAccessor.clear()
            self.stdout.write(
                self.style.SUCCESS(
                    f"Created {len(products)} products and {len(sales)} sales."
                )
            )
        else:
            self.stdout.write(self.style.WARNING("Nothing new to create."))

    def __get_categories(self) -> dict[str, Category]:
        """Return categories by English name, creating the missing ones."""
        categories: dict[str, Category] = {}
        for category in Category.objects.filter(deleted_at__isnull=True):
            categories[category.name_en] = category

        new_categories: list[Category] = []
        for name_en, name_ru, name_kk in self.CATALOG:
            if name_en not in categories:
                new_categories.append(
                    Category(
                        name=name_en,
                        name_en=name_en,
                        name_ru=name_ru,
                        name_kk=name_kk,
                    )
                )

        Category.objects.bulk_create(new_categories)
        for category in new_categories:
            categories[category.name_en] = category
        return categories

    def __create_products(
        self,
        categories: dict[str, Category],
        stock: int,
    ) -> list[Product]:
        """Create products that don't exist yet. Skip known SKUs."""
        used_skus: set[str] = set(
            Product.objects.filter(deleted_at__isnull=True).values_list(
                "sku", flat=True
            )
        )

        new_products: list[Product] = []
        for (
            category_en,
            category_ru,
            category_kk,
        ), items in self.CATALOG.items():
            for name_en, name_ru, name_kk, sku, price in items:
                if sku in used_skus:
                    continue
                used_skus.add(sku)
                new_products.append(
                    Product(
                        category=categories[category_en],
                        name=name_en,
                        name_en=name_en,
                        name_ru=name_ru,
                        name_kk=name_kk,
                        sku=sku,
                        price=Decimal(price),
                        stock=stock,
                    )
                )

        Product.objects.bulk_create(new_products)
        return new_products

    def __create_sales(self, count: int) -> list[Sale]:
        """Create sales in all statuses and take the sold items from stock."""
        products: list[Product] = list(
            Product.objects.alive().filter(is_active=True, stock__gt=0)
        )
        if count == 0 or not products:
            return []

        cashier: ClubUser = self.__get_cashier()
        customers: list[ClubUser] = list(
            ClubUser.objects.alive().filter(is_staff=False)
        )
        now: datetime = timezone.now()

        sales: list[Sale] = []
        items: list[SaleItem] = []
        for _ in range(count):
            in_stock: list[Product] = [
                product for product in products if product.stock > 0
            ]
            if not in_stock:
                break

            sale: Sale = Sale(
                cashier=cashier,
                status=random.choices(
                    list(self.STATUS_WEIGHTS),
                    weights=list(self.STATUS_WEIGHTS.values()),
                )[0],
            )
            if customers and random.random() >= self.WALKIN_RATE:
                sale.customer = random.choice(customers)
            sales.append(sale)

            chosen: list[Product] = random.sample(
                in_stock, random.randint(1, min(self.MAX_ITEMS, len(in_stock)))
            )
            for product in chosen:
                quantity: int = random.randint(
                    1, min(self.MAX_QUANTITY, product.stock)
                )
                items.append(
                    SaleItem(
                        sale=sale,
                        product=product,
                        quantity=quantity,
                        unit_price=product.price,
                    )
                )
                if sale.status != Sale.Status.CANCELED:
                    product.stock -= quantity  # A canceled sale returns items.

        Sale.objects.bulk_create(sales)
        SaleItem.objects.bulk_create(items)
        Product.objects.bulk_update(products, ["stock"])
        for sale in sales:
            # auto_now_add wrote the current time, so set the day here.
            if sale.status != Sale.Status.OPEN:
                sale.created_at = now - timedelta(
                    days=random.randint(0, 30), hours=random.randint(0, 10)
                )
        Sale.objects.bulk_update(sales, ["created_at"])
        return sales

    def __get_cashier(self) -> ClubUser:
        """Use an active staff member, or create a cashier who can't log in."""
        cashier = (
            ClubUser.objects.alive()
            .filter(is_staff=True, is_active=True)
            .first()
        )
        if cashier is None:
            cashier = ClubUser.objects.create_user(
                email=self.CASHIER_EMAIL,
                first_name="Test",
                last_name="Cashier",
                role=ClubUser.UserRole.ADMIN,
                is_staff=True,
            )
        return cashier
