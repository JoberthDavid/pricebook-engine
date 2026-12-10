from rest_framework.routers import SimpleRouter

from indices.api import (
    AdjustmentIndexRevisionViewSet,
    AdjustmentIndexValueViewSet,
    AdjustmentIndexViewSet,
    IndexPublicationViewSet,
)

router = SimpleRouter()
router.register(r"indices-reajustamento", AdjustmentIndexViewSet, basename="AdjustmentIndex")
router.register(r"indices-reajustamento-valores", AdjustmentIndexValueViewSet, basename="AdjustmentIndexValue")
router.register(r"indices-reajustamento-revisoes", AdjustmentIndexRevisionViewSet, basename="AdjustmentIndexRevision")
router.register(r"indices-reajustamento-publicacoes", IndexPublicationViewSet, basename="IndexPublication")

urlpatterns = router.urls
