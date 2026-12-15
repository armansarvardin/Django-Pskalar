import logging
from collections.abc import Callable
from functools import partial
from time import monotonic
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.http import HttpRequest, HttpResponse
from django.utils.translation import override
from redis.exceptions import RedisError

from apps.maintenance.models import MaintenanceProfile


logger = logging.getLogger(__name__)
LANGUAGE_CACHE_SECONDS = 60 * 60 * 24
REDIS_FAILURE_COOLDOWN_SECONDS = 30
_redis_retry_after = 0.0


def _language_cache_key(user_id: int) -> str:
    return f'maintenance:preferred-language:{user_id}'


@receiver([post_save, post_delete], sender=MaintenanceProfile)
def clear_language_cache(
    sender: type[MaintenanceProfile],
    instance: MaintenanceProfile,
    **kwargs: Any,
) -> None:
    transaction.on_commit(
        partial(cache.delete, _language_cache_key(instance.user_id)),
        robust=True,
    )


class MaintenanceLanguageMiddleware:
    def __init__(
        self,
        get_response: Callable[[HttpRequest], HttpResponse],
    ) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        language = self._get_language(request)
        with override(language):
            setattr(request, 'LANGUAGE_CODE', language)
            response = self.get_response(request)
        response['Content-Language'] = language
        return response

    def _get_language(self, request: HttpRequest) -> str:
        user = getattr(request, 'user', None)
        request_language = getattr(
            request,
            'LANGUAGE_CODE',
            settings.LANGUAGE_CODE,
        )
        if not user or not user.is_authenticated:
            return request_language

        cache_key = _language_cache_key(user.pk)
        language = None
        redis_available = monotonic() >= _redis_retry_after
        if redis_available:
            try:
                language = cache.get(cache_key)
            except RedisError as error:
                self._mark_redis_unavailable(user.pk, error)
                redis_available = False

        if language is None:
            language = MaintenanceProfile.objects.filter(
                user_id=user.pk,
            ).values_list('preferred_language', flat=True).first()
            if language is None:
                # No profile: do not cache, so ClubUser language changes apply at once.
                return request_language
            if redis_available:
                try:
                    cache.set(
                        cache_key,
                        language,
                        timeout=LANGUAGE_CACHE_SECONDS,
                    )
                except RedisError as error:
                    self._mark_redis_unavailable(user.pk, error)

        supported_languages = dict(settings.LANGUAGES)
        if language not in supported_languages:
            raise ValueError(f'Unsupported preferred language: {language}')
        return language

    @staticmethod
    def _mark_redis_unavailable(user_id: int, error: RedisError) -> None:
        global _redis_retry_after
        _redis_retry_after = monotonic() + REDIS_FAILURE_COOLDOWN_SECONDS
        logger.warning(
            'Redis language cache is unavailable for user %s: %s',
            user_id,
            error,
        )
