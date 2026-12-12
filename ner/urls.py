from rest_framework.routers import SimpleRouter

from ner.api import PluviometricStationViewSet

router = SimpleRouter()
router.register(r"estacoes-pluviometricas", PluviometricStationViewSet, basename="PluviometricStation")

urlpatterns = router.urls
