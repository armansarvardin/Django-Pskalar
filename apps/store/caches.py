from typing import Any, Optional

from django.contrib.auth import get_user_model
from django.core.cache import cache


# Subtask 1: Product list cache + clear
class ProductListCacheAccessor:

    KEY_PREFIX = "store:products:list"
    TIMEOUT = 60 * 5  # 5 minutes

    @classmethod
    def make_key(
        cls, is_staff: bool, language: str, page: str, page_size: str
    ) -> str:
        """store:products:list:<role>:<language>:<page>:<page_size>"""
        role: str = "staff" if is_staff else "customer"
        return f"{cls.KEY_PREFIX}:{role}:{language}:{page}:{page_size}"

    @classmethod
    def get(cls, key: str) -> Optional[dict[str, Any]]:
        return cache.get(key)

    @classmethod
    def set(cls, key: str, data: dict[str, Any]) -> None:
        cache.set(key, data, timeout=cls.TIMEOUT)

    @classmethod
    def clear(cls) -> None:
        """Delete all pages, for all languages.

        Call it after every change of products.
        """
        cache.delete_pattern(f"{cls.KEY_PREFIX}:*")


# Subtask 2: Preferred language cache
class PreferredLanguageCacheAccessor:

    KEY_PREFIX = "store:preferred_language"
    TIMEOUT = 60 * 60 * 24  # 24 hours

    @classmethod
    def make_key(cls, user_id: int | str) -> str:
        """store:preferred_language:<user_id>"""
        return f"{cls.KEY_PREFIX}:{user_id}"

    @classmethod
    def get(cls, user_id: int | str) -> Optional[str]:
        """Returns the language from the cache.

        If it isn't there, from the database.
        """
        key: str = cls.make_key(user_id)
        language: Optional[str] = cache.get(key)

        if language is None:
            language = (
                get_user_model()
                .objects.filter(id=user_id)
                .values_list("preferred_language", flat=True)
                .first()
            )
            if language is not None:
                cls.set(user_id, language)

        return language

    @classmethod
    def set(cls, user_id: int | str, language: str) -> None:
        cache.set(cls.make_key(user_id), language, timeout=cls.TIMEOUT)

    @classmethod
    def delete(cls, user_id: int | str) -> None:
        cache.delete(cls.make_key(user_id))


# Subtask 3: Low-stock alert flag
class LowStockAlertCacheAccessor:

    KEY_PREFIX = "store:low_stock_alert"
    TIMEOUT = 60 * 60 * 24  # 24 hours: at most one email per product per day

    @classmethod
    def make_key(cls, product_id: int | str) -> str:
        """store:low_stock_alert:<product_id>"""
        return f"{cls.KEY_PREFIX}:{product_id}"

    @classmethod
    def mark_sent(cls, product_id: int | str) -> bool:
        """True if the mark is new (send the email).

        False if it was already there.
        """
        return bool(
            cache.add(cls.make_key(product_id), 1, timeout=cls.TIMEOUT)
        )

    @classmethod
    def delete(cls, product_id: int | str) -> None:
        """After a restock: the next low stock should send an email again."""
        cache.delete(cls.make_key(product_id))
