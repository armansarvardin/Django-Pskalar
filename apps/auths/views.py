from functools import partial
from typing import Any

from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import BaseThrottle
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from apps.auths import serializers, verification
from apps.auths.models import ClubUser
from apps.auths.tasks import send_verification_code
from apps.auths.throttles import (
    LoginRateThrottle,
    PasswordRateThrottle,
    RegisterRateThrottle,
    ResendCodeRateThrottle,
    VerifyRateThrottle,
)
from apps.auths.tokens import (
    ACCESS_TOKEN_HEADER,
    REFRESH_TOKEN_HEADER,
    blacklist_all_tokens,
    data_with_refresh,
    token_headers,
)

HTTP_GET_METHOD = "GET"
HTTP_DELETE_METHOD = "DELETE"
RESEND_ACCEPTED_MESSAGE = _(
    "If the account exists and is awaiting verification, "
    "a new code has been sent"
)


class UserViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    def get_throttles(self) -> list[BaseThrottle]:
        # DELETE /me checks the password, so it gets the strict limit;
        # GET and PATCH /me stay unlimited.
        if self.action == 'me' and self.request.method == HTTP_DELETE_METHOD:
            return [PasswordRateThrottle()]
        return super().get_throttles()

    @action(
        methods=['post'],
        detail=False,
        permission_classes=[AllowAny],
        throttle_classes=[RegisterRateThrottle],
    )
    def register(self, request: Request) -> Response:
        serializer = serializers.RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user: ClubUser = serializer.save()
        # Registration counts as the first send, so an immediate resend
        # hits the cooldown.
        verification.start_cooldown(user.pk)
        transaction.on_commit(partial(send_verification_code.delay, user.pk))
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(
        methods=['post'],
        detail=False,
        permission_classes=[AllowAny],
        throttle_classes=[VerifyRateThrottle],
    )
    def verify(self, request: Request) -> Response:
        serializer = serializers.VerifyEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user: ClubUser = serializer.save()
        return Response(
            serializers.UserSerializer(user).data, status=status.HTTP_200_OK,
        )

    @action(
        methods=['post'],
        detail=False,
        url_path='verify/resend',
        permission_classes=[AllowAny],
        throttle_classes=[ResendCodeRateThrottle],
    )
    def resend_code(self, request: Request) -> Response:
        serializer = serializers.ResendCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email: str = serializer.validated_data['email'].lower()
        user = ClubUser.objects.awaiting_verification().filter(
            email=email,
        ).first()
        if user is not None and verification.start_cooldown(user.pk):
            send_verification_code.delay(user.pk)
        # Same answer whether or not the account exists: no user enumeration.
        return Response(
            {'detail': RESEND_ACCEPTED_MESSAGE},
            status=status.HTTP_202_ACCEPTED,
        )

    @action(
        methods=['post'],
        detail=False,
        permission_classes=[AllowAny],
        throttle_classes=[LoginRateThrottle],
    )
    def login(self, request: Request) -> Response:
        serializer = serializers.LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user: ClubUser = serializer.validated_data['user']
        return Response(
            serializers.UserSerializer(user).data,
            status=status.HTTP_200_OK,
            headers=token_headers(user),
        )

    @action(methods=['post'], detail=False, permission_classes=[AllowAny])
    def logout(self, request: Request) -> Response:
        serializer = serializers.LogoutSerializer(
            data=data_with_refresh(request),
        )
        serializer.is_valid(raise_exception=True)
        try:
            RefreshToken(serializer.validated_data['refresh']).blacklist()
        except TokenError as error:
            raise InvalidToken(error.args[0]) from error
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(methods=['get', 'patch', 'delete'], detail=False)
    def me(self, request: Request) -> Response:
        if request.method == HTTP_GET_METHOD:
            return Response(
                serializers.UserSerializer(request.user).data,
                status=status.HTTP_200_OK,
            )
        if request.method == HTTP_DELETE_METHOD:
            confirm = serializers.CurrentPasswordSerializer(
                data=request.data, context={'request': request},
            )
            confirm.is_valid(raise_exception=True)
            request.user.delete()
            blacklist_all_tokens(request.user)
            return Response(status=status.HTTP_204_NO_CONTENT)
        serializer = serializers.UserUpdateSerializer(
            request.user, data=request.data, partial=True,
        )
        serializer.is_valid(raise_exception=True)
        user: ClubUser = serializer.save()
        return Response(
            serializers.UserSerializer(user).data, status=status.HTTP_200_OK,
        )

    @action(
        methods=['post'],
        detail=False,
        url_path='me/password',
        throttle_classes=[PasswordRateThrottle],
    )
    def change_password(self, request: Request) -> Response:
        serializer = serializers.PasswordChangeSerializer(
            data=request.data, context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        user: ClubUser = serializer.save()
        # Old sessions must not survive a password change: revoke them and
        # hand out a fresh pair.
        blacklist_all_tokens(user)
        return Response(
            serializers.UserSerializer(user).data,
            status=status.HTTP_200_OK,
            headers=token_headers(user),
        )


class HeaderTokenRefreshView(TokenRefreshView):
    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.get_serializer(data=data_with_refresh(request))
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as error:
            raise InvalidToken(error.args[0]) from error
        tokens: dict[str, str] = dict(serializer.validated_data)
        response = Response(status=status.HTTP_200_OK)
        response[ACCESS_TOKEN_HEADER] = tokens['access']
        if 'refresh' in tokens:
            response[REFRESH_TOKEN_HEADER] = tokens['refresh']
        return response
