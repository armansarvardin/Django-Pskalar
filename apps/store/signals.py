from typing import Any, Optional

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.store.caches import (
    PreferredLanguageCacheAccessor,
    ProductListCacheAccessor,
)
from apps.store.models import Category, Product


@receiver(post_save, sender=Product)
@receiver(post_save, sender=Category)
def clear_product_list_cache(
    sender: Any, instance: Any, **kwargs: Any
) -> None:
    ProductListCacheAccessor.clear()


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def clear_preferred_language_cache(
    sender: Any,
    instance: Any,
    update_fields: Optional[frozenset[str]] = None,
    **kwargs: Any,
) -> None:
    if update_fields is None or "preferred_language" in update_fields:
        PreferredLanguageCacheAccessor.delete(instance.pk)
