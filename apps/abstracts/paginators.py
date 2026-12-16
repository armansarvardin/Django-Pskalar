from typing import Any

from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response


class ProjectPageNumberPagination(PageNumberPagination):
    """Page numbers with a page size the client can change."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data: list[Any]) -> Response:
        """Add the current page and the number of pages to the response."""
        response = super().get_paginated_response(data)
        response.data["page"] = self.page.number
        response.data["total_pages"] = self.page.paginator.num_pages
        return response
