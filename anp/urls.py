from rest_framework.routers import SimpleRouter

from anp.api import (
    AsphaltOriginViewSet,
    AsphaltPriceRevisionViewSet,
    AsphaltPriceViewSet,
    AsphaltProductViewSet,
    IcmsRateViewSet,
    PricePublicationViewSet,
)

router = SimpleRouter()
router.register(r"origens-asfalticas", AsphaltOriginViewSet, basename="AsphaltOrigin")
router.register(r"aliquotas-icms", IcmsRateViewSet, basename="IcmsRate")
router.register(r"precos-asfalticos-produtos", AsphaltProductViewSet, basename="AsphaltProduct")
router.register(r"precos-asfalticos-revisoes", AsphaltPriceRevisionViewSet, basename="AsphaltPriceRevision")
router.register(r"precos-asfalticos-publicacoes", PricePublicationViewSet, basename="PricePublication")
router.register(r"precos-asfalticos", AsphaltPriceViewSet, basename="AsphaltPrice")

urlpatterns = router.urls
