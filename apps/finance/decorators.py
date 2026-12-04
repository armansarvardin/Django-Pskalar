from functools import wraps

from django.utils.translation import gettext as _
from django_ratelimit.core import get_usage
from rest_framework.response import Response
from rest_framework.status import HTTP_429_TOO_MANY_REQUESTS

SCOPES = ("user", "ip", "user_or_ip")
PERIODS = ("s", "m")


def finance_rate_limit(rate="5/m", scope="user_or_ip"):
    if scope not in SCOPES:
        raise ValueError("Unknown rate-limit scope")

    number, separator, period = rate.partition("/")

    if (
        separator != "/"
        or not number.isdigit()
        or int(number) <= 0
        or period not in PERIODS
    ):
        raise ValueError("Invalid rate format. Use 'N/s' or 'N/m'.")

    def decorator(view_method):
        @wraps(view_method)
        def wrapper(self, request, *args, **kwargs):
            usage = get_usage(
                request,
                group=f"finance:{view_method.__qualname__}",
                key=scope,
                rate=rate,
                increment=True,
            )

            if usage is not None and usage["should_limit"]:
                retry_after = max(1, usage["time_left"])

                return Response(
                    {
                        "detail": _("Too many requests. Please try again later."),
                        "retry_after": retry_after,
                    },
                    status=HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(retry_after)},
                )
            return view_method(self, request, *args, **kwargs)

        return wrapper

    return decorator