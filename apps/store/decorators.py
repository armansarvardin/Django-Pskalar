from functools import wraps
from typing import Any, Callable, Optional, Type

from django.db.models import QuerySet
from django.utils.translation import gettext
from django_ratelimit.core import get_usage
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.serializers import Serializer
from rest_framework.status import (
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
    HTTP_429_TOO_MANY_REQUESTS,
)


# Subtask 1
def find_queryset_object_by_query_pk(
    queryset: QuerySet, entity_name: str
) -> Callable:

    def decorator(func: Callable) -> Callable:

        @wraps(func)
        def wrapper(
            self, request: DRFRequest, *args: Any, **kwargs: Any
        ) -> DRFResponse:
            pk: str = str(kwargs.get("pk", ""))
            if not pk.isdigit():
                return DRFResponse(
                    data={
                        "detail": gettext("%(entity)s ID must be a number.")
                        % {"entity": entity_name}
                    },
                    status=HTTP_400_BAD_REQUEST,
                )
            try:
                obj: Any = queryset.get(pk=pk)
            except queryset.model.DoesNotExist:
                return DRFResponse(
                    data={
                        "detail": gettext(
                            "%(entity)s with ID %(pk)s hasn't been found."
                        )
                        % {"entity": entity_name, "pk": pk}
                    },
                    status=HTTP_404_NOT_FOUND,
                )

            self.check_object_permissions(request, obj)
            kwargs["object"] = obj
            return func(self, request, *args, **kwargs)

        return wrapper

    return decorator


# Subtask 2:
def validate_serializer_data(serializer_class: Type[Serializer]) -> Callable:

    def decorator(func: Callable) -> Callable:

        @wraps(func)
        def wrapper(
            self, request: DRFRequest, *args: Any, **kwargs: Any
        ) -> DRFResponse:
            if request.method in ("POST", "PUT", "PATCH"):
                data: Any = request.data
            else:
                data = request.query_params

            serializer: Serializer = serializer_class(
                instance=kwargs.get("object"),
                data=data,
                partial=request.method == "PATCH",
                context={"request": request},
            )
            if not serializer.is_valid():
                return DRFResponse(
                    data=serializer.errors, status=HTTP_400_BAD_REQUEST
                )

            kwargs["serializer"] = serializer
            kwargs["validated_data"] = dict(serializer.validated_data)
            return func(self, request, *args, **kwargs)

        return wrapper

    return decorator


# Subtask 3:
THROTTLE_SCOPES = ("user", "ip", "user_or_ip")
THROTTLE_PERIODS = ("s", "m")  # per second, per minute


def throttle(rate: str, scope: str = "user_or_ip") -> Callable:

    if scope not in THROTTLE_SCOPES:
        raise ValueError(
            f"scope must be one of {THROTTLE_SCOPES}, got '{scope}'"
        )

    number, _, period = rate.partition("/")
    if not number.isdigit() or period not in THROTTLE_PERIODS:
        raise ValueError(f"rate must look like '10/m' or '2/s', got '{rate}'")

    def decorator(func: Callable) -> Callable:

        @wraps(func)
        def wrapper(
            self, request: DRFRequest, *args: Any, **kwargs: Any
        ) -> DRFResponse:
            usage: Optional[dict[str, Any]] = get_usage(
                request,
                # every endpoint has its own counter
                group=f"store:{func.__qualname__}",
                key=scope,
                rate=rate,
                increment=True,
            )
            if usage is not None and usage["should_limit"]:
                retry_after: int = max(1, usage["time_left"])
                response = DRFResponse(
                    data={
                        "detail": gettext(
                            "Too many requests. Please try again later."
                        ),
                        "retry_after": retry_after,
                    },
                    status=HTTP_429_TOO_MANY_REQUESTS,
                )
                response["Retry-After"] = str(retry_after)
                return response
            return func(self, request, *args, **kwargs)

        return wrapper

    return decorator
