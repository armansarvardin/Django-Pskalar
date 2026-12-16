from typing import Callable, Optional

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.utils import translation
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

from apps.store.caches import PreferredLanguageCacheAccessor


class StoreLanguageMiddleware:
    """
    For store requests (/api/v1/store/...): switch Django to the user's
    preferred language.
    The language comes from Redis, so there is no SQL query on most requests.
    """

    STORE_URL_PREFIX = "/api/v1/store/"
    AUTH_HEADER_PREFIX = "Bearer "

    def __init__(
        self, get_response: Callable[[HttpRequest], HttpResponse]
    ) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path.startswith(self.STORE_URL_PREFIX):
            language: Optional[str] = self.get_user_language(request)
            if language in dict(settings.LANGUAGES):
                translation.activate(language)
                request.LANGUAGE_CODE = language

        return self.get_response(request)

    def get_user_language(self, request: HttpRequest) -> Optional[str]:
        """Authorization:

        Bearer <token> -> user_id -> language (Redis, then DB).
        """
        header: str = request.headers.get("Authorization", "")
        if not header.startswith(self.AUTH_HEADER_PREFIX):
            return None

        raw_token: str = header[len(self.AUTH_HEADER_PREFIX) :]
        try:
            token = AccessToken(raw_token)
        except TokenError:
            return None

        return PreferredLanguageCacheAccessor.get(token["user_id"])
