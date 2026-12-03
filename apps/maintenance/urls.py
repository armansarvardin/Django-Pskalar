from rest_framework.routers import DefaultRouter

from apps.maintenance.views import (
    MaintenanceProfileViewSet,
    MaintenanceTicketViewSet,
)


router = DefaultRouter()
router.register(
    'preferences',
    MaintenanceProfileViewSet,
    basename='maintenance-profile',
)
router.register('tickets', MaintenanceTicketViewSet, basename='maintenance-ticket')

urlpatterns = router.urls
