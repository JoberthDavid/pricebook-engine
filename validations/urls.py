from rest_framework.routers import SimpleRouter

from validations.api import CompositionValidationViewSet

router = SimpleRouter()
router.register(r"validacoes-composicoes", CompositionValidationViewSet, basename="CompositionValidation")

urlpatterns = router.urls
