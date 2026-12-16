from rest_framework.request import Request
from rest_framework.serializers import Serializer


def get_query_filters(
    request: Request,
    serializer_class: type[Serializer],
) -> dict[str, object]:
    """Check the query parameters and return them as queryset lookups.

    A filter serializer names the parameter, and ``source`` is the lookup:
    ``date_from = DateField(source="paid_at__date__gte", required=False)``.
    Empty parameters are ignored, wrong values give a 400 response.
    """
    data = {key: value for key, value in request.query_params.items() if value}
    serializer = serializer_class(data=data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)
