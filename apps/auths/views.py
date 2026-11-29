from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from apps.auths.models import User
from apps.auths.serializers import UserSerializer, UserCreateSerializer


class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.filter(deleted_at__isnull=True)
    permission_classes = [permissions.IsAuthenticated]

    def login(self, request:  Request):
        pass

    def register(self, request: Request):
        pass

    def get_serializer_class(self):
        if self.action == 'create':
            return UserCreateSerializer
        return UserSerializer


# class HeaderRefreshTokenViewSet(TokenRefreshView):
#     @action(methods=['post'])
#     def post(self, request: Request, *args, **kwargs) -> Response:
#         pass