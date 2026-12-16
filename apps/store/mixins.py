from typing import Any, Optional, Type

from rest_framework.pagination import BasePagination
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.serializers import Serializer
from rest_framework.status import HTTP_200_OK


class DRFResponseMixin:

    def get_drf_response(
        self,
        request: DRFRequest,
        data: Any,
        serializer_class: Type[Serializer],
        many: bool = False,
        paginator: Optional[BasePagination] = None,
        status_code: int = HTTP_200_OK,
    ) -> DRFResponse:

        if many and paginator is not None:
            page: list[Any] = paginator.paginate_queryset(
                data, request, view=self
            )
            serializer: Serializer = serializer_class(
                page, many=True, context={"request": request}
            )
            return paginator.get_paginated_response(serializer.data)

        serializer = serializer_class(
            data, many=many, context={"request": request}
        )
        return DRFResponse(data=serializer.data, status=status_code)
