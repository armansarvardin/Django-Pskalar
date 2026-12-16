from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.auths.views import HeaderTokenRefreshView, UserViewSet

router = DefaultRouter()
router.register(r'users', UserViewSet, basename='users')

urlpatterns = [
    path(
        'token/refresh/',
        HeaderTokenRefreshView.as_view(),
        name='token-refresh',
    ),
    *router.urls,
]
