from functools import wraps

from django.utils.translation import gettext as _
from django_ratelimit.core import get_usage
from rest_framework.response import Response
from rest_framework.status import HTTP_429_TOO_MANY_REQUESTS


def throttle(rate, scope="user_or_ip"):
    if scope not in ("user", "ip", "user_or_ip"):
        raise ValueError("Unknown rate-limit scope")

    def decorator(view_method):
        @wraps(view_method)
        def wrapper(self, request, *args, **kwargs):
            usage = get_usage(
                request,
                group=f"rental:{view_method.__qualname__}",
                key=scope,
                rate=rate,
                increment=True,
            )
            if usage and usage["should_limit"]:
                wait = max(1, usage["time_left"])
                return Response(
                    {
                        "detail": _("Too many requests. Please try again later."),
                        "retry_after": wait,
                    },
                    status=HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(wait)},
                )
            return view_method(self, request, *args, **kwargs)

        return wrapper

    return decorator
