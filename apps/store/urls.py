from rest_framework.routers import DefaultRouter

from apps.store.views import (
    CategoryViewSet,
    ProductViewSet,
    SaleItemViewSet,
    SaleViewSet,
)

router = DefaultRouter(trailing_slash=False)
router.register(
    prefix="categories", viewset=CategoryViewSet, basename="store-category"
)
router.register(
    prefix="products", viewset=ProductViewSet, basename="store-product"
)
router.register(prefix="sales", viewset=SaleViewSet, basename="store-sale")
router.register(
    prefix="sale-items", viewset=SaleItemViewSet, basename="store-sale-item"
)

urlpatterns = router.urls
