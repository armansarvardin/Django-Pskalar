from typing import Any

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from apps.auths import serializers

ACCESS_TOKEN_HEADER = 'X-Access-Token'
REFRESH_TOKEN_HEADER = 'X-Refresh-Token'
HTTP_GET_METHOD = "GET"


class UserViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    @action(methods=['post'], detail=False, permission_classes=[AllowAny])
    def register(self, request: Request) -> Response:
        serializer = serializers.RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(methods=['post'], detail=False, permission_classes=[AllowAny])
    def login(self, request: Request) -> Response:
        serializer = serializers.LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        refresh_token = RefreshToken.for_user(user)
        headers = {
            ACCESS_TOKEN_HEADER: str(refresh_token.access_token),
            REFRESH_TOKEN_HEADER: str(refresh_token),
        }
        return Response(serializers.UserSerializer(user).data, status=status.HTTP_200_OK, headers=headers)

    @action(methods=['get', 'patch'], detail=False)
    def me(self, request: Request) -> Response:
        if request.method == HTTP_GET_METHOD:
            return Response(serializers.UserSerializer(request.user).data, status=status.HTTP_200_OK)
        serializer = serializers.UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)


class HeaderTokenRefreshView(TokenRefreshView):
    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        if 'refresh' not in data and REFRESH_TOKEN_HEADER in request.headers:
            data['refresh'] = request.headers[REFRESH_TOKEN_HEADER]
        serializer = self.get_serializer(data=data)
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as error:
            raise InvalidToken(error.args[0]) from error
        tokens = dict(serializer.validated_data)
        response = Response(status=status.HTTP_200_OK)
        response[ACCESS_TOKEN_HEADER] = tokens['access']
        if 'refresh' in tokens:
            response[REFRESH_TOKEN_HEADER] = tokens['refresh']
        return response
