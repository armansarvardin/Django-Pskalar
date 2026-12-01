from functools import partial

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import translation
from django.utils.cache import patch_vary_headers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.settings import api_settings


def language_key(user_id):
    return f"rental:preferred_language:{user_id}"


def activate_profile(request, user_id):
    key = language_key(user_id)
    language = cache.get(key)
    if language is None:
        language = (
            get_user_model()
            .objects.filter(pk=user_id)
            .values_list(
                "preferred_language",
                flat=True,
            )
            .first()
        )
        if language:
            cache.set(key, language, timeout=24 * 60 * 60)
    if language:
        translation.activate(language)
        request.LANGUAGE_CODE = language


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def invalidate_language(sender, instance, update_fields, **kwargs):
    if update_fields is None or "preferred_language" in update_fields:
        transaction.on_commit(partial(cache.delete, language_key(instance.pk)))


class UserLanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.jwt = JWTAuthentication()

    def __call__(self, request):
        header = self.jwt.get_header(request)
        if header:
            try:
                raw_token = self.jwt.get_raw_token(header)
                if raw_token:
                    token = self.jwt.get_validated_token(raw_token)
                    activate_profile(request, token[api_settings.USER_ID_CLAIM])
            except (AuthenticationFailed, KeyError):
                pass  # The view handles invalid credentials.
        elif request.user.is_authenticated:
            activate_profile(request, request.user.pk)
        response = self.get_response(request)
        patch_vary_headers(response, ("Authorization", "Cookie"))
        return response
