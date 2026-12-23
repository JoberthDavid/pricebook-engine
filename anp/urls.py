from rest_framework.routers import SimpleRouter

from anp.api import (
    AsphaltOriginViewSet,
    AsphaltPriceRevisionViewSet,
    AsphaltPriceViewSet,
    AsphaltProductViewSet,
    IcmsRateViewSet,
    IcmsRouteViewSet,
    PricePublicationViewSet,
    SicroMaterialViewSet,
    SicroPriceViewSet,
)

router = SimpleRouter()
router.register(r"origens-asfalticas", AsphaltOriginViewSet, basename="AsphaltOrigin")
router.register(r"aliquotas-icms-interestaduais", IcmsRouteViewSet, basename="IcmsRoute")
router.register(r"aliquotas-icms", IcmsRateViewSet, basename="IcmsRate")
router.register(r"precos-asfalticos-produtos", AsphaltProductViewSet, basename="AsphaltProduct")
router.register(r"precos-asfalticos-sicro-materiais", SicroMaterialViewSet, basename="SicroAsphaltMaterial")
router.register(r"precos-asfalticos-sicro", SicroPriceViewSet, basename="AsphaltSicroPrice")
router.register(r"precos-asfalticos-revisoes", AsphaltPriceRevisionViewSet, basename="AsphaltPriceRevision")
router.register(r"precos-asfalticos-publicacoes", PricePublicationViewSet, basename="PricePublication")
router.register(r"precos-asfalticos", AsphaltPriceViewSet, basename="AsphaltPrice")

urlpatterns = router.urls
