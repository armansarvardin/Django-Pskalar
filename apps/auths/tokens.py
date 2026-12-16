from typing import Any

from rest_framework.request import Request
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

from apps.auths.models import ClubUser

ACCESS_TOKEN_HEADER = 'X-Access-Token'
REFRESH_TOKEN_HEADER = 'X-Refresh-Token'


def token_headers(user: ClubUser) -> dict[str, str]:
    """Issue a new token pair and return it as response headers."""
    refresh_token = RefreshToken.for_user(user)
    return {
        ACCESS_TOKEN_HEADER: str(refresh_token.access_token),
        REFRESH_TOKEN_HEADER: str(refresh_token),
    }


def data_with_refresh(request: Request) -> dict[str, Any]:
    """Request body; the refresh token may come from X-Refresh-Token."""
    if hasattr(request.data, 'copy'):
        data = request.data.copy()
    else:
        data = dict(request.data)
    if 'refresh' not in data and REFRESH_TOKEN_HEADER in request.headers:
        data['refresh'] = request.headers[REFRESH_TOKEN_HEADER]
    return data


def blacklist_all_tokens(user: ClubUser) -> None:
    """Revoke every refresh token issued to the user.

    Access tokens still live until they expire.
    """
    outstanding = OutstandingToken.objects.filter(
        user=user, blacklistedtoken__isnull=True,
    )
    for token in outstanding:
        BlacklistedToken.objects.get_or_create(token=token)
