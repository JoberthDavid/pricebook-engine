from rest_framework.routers import SimpleRouter

from anp.api import AsphaltPriceViewSet, AsphaltProductViewSet, SicroPriceViewSet

router = SimpleRouter()
router.register(r"precos-asfalticos-produtos", AsphaltProductViewSet, basename="AsphaltProduct")
router.register(r"precos-asfalticos-sicro", SicroPriceViewSet, basename="AsphaltSicroPrice")
router.register(r"precos-asfalticos", AsphaltPriceViewSet, basename="AsphaltPrice")

urlpatterns = router.urls
