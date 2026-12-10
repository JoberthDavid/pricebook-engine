from rest_framework.routers import SimpleRouter

from indices.api import AdjustmentIndexValueViewSet, AdjustmentIndexViewSet

router = SimpleRouter()
router.register(r"indices-reajustamento", AdjustmentIndexViewSet, basename="AdjustmentIndex")
router.register(r"indices-reajustamento-valores", AdjustmentIndexValueViewSet, basename="AdjustmentIndexValue")

urlpatterns = router.urls
