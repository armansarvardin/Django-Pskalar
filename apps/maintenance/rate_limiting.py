from collections.abc import Callable
from functools import wraps
from hashlib import sha256
from time import time
from typing import Literal

from redis.exceptions import RedisError
from rest_framework.exceptions import APIException, Throttled
from rest_framework.request import Request
from rest_framework.response import Response

from apps.maintenance.redis_client import redis_client


RateLimitScope = Literal['user', 'ip', 'user_or_ip']
RateLimitPeriod = Literal['second', 'minute']
ViewFunction = Callable[..., Response]


class RedisUnavailable(APIException):
    status_code = 503
    default_detail = 'Rate-limit storage is temporarily unavailable.'
    default_code = 'redis_unavailable'


_INCREMENT_AND_SET_EXPIRY = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return count
"""


def rate_limit(
    max_requests: int,
    period: RateLimitPeriod,
    scope: RateLimitScope,
) -> Callable[[ViewFunction], ViewFunction]:
    if max_requests < 1:
        raise ValueError('max_requests must be greater than zero')
    if period not in {'second', 'minute'}:
        raise ValueError("period must be 'second' or 'minute'")
    if scope not in {'user', 'ip', 'user_or_ip'}:
        raise ValueError("scope must be 'user', 'ip', or 'user_or_ip'")

    seconds_per_period = {'second': 1, 'minute': 60}[period]

    def decorate(view_function: ViewFunction) -> ViewFunction:
        @wraps(view_function)
        def wrapped(
            view: object,
            request: Request,
            *args: object,
            **kwargs: object,
        ) -> Response:
            identity = _get_identity(request, scope)
            identity_hash = sha256(identity.encode('utf-8')).hexdigest()
            period_number = int(time() // seconds_per_period)
            redis_key = (
                f'maintenance:rate:{view_function.__qualname__}:'
                f'{identity_hash}:{period_number}'
            )
            try:
                request_count = int(
                    redis_client.eval(
                        _INCREMENT_AND_SET_EXPIRY,
                        1,
                        redis_key,
                        seconds_per_period + 1,
                    )
                )
            except RedisError as error:
                raise RedisUnavailable() from error

            if request_count > max_requests:
                time_left = (
                    (period_number + 1) * seconds_per_period - time()
                )
                raise Throttled(wait=max(time_left, 0.1))

            return view_function(view, request, *args, **kwargs)

        return wrapped

    return decorate


def _get_identity(request: Request, scope: RateLimitScope) -> str:
    user_id = getattr(request.user, 'pk', None)
    ip_address = request.META.get('REMOTE_ADDR')

    if scope == 'user':
        if user_id is None:
            raise ValueError("The 'user' scope requires an authenticated user.")
        return f'user:{user_id}'
    if scope == 'ip':
        if not ip_address:
            raise ValueError('The request does not contain a client IP address.')
        return f'ip:{ip_address}'
    if user_id is not None:
        return f'user:{user_id}'
    if ip_address:
        return f'ip:{ip_address}'
    raise ValueError('The request has neither an authenticated user nor an IP.')
