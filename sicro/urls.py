"""
Rotas da API do catálogo do SICRO. As URLs são as mesmas de antes (do
antigo app `api`); o config/urls.py junta as rotas de todos os apps na
raiz, com a página inicial da API listando todas.
"""

from rest_framework import routers
from sicro.api.viewsets import (
    SourceFileViewSet,
    GenericItemViewSet,
    CompositionItemViewSet,
    EquipmentItemViewSet,
    WorkmanItemViewSet,
    MaterialItemViewSet,
    UnitViewSet,
    MonetaryValueViewSet,
    CompositionViewSet
)
from sicro.api.unit_mass import UnitMassViewSet
from sicro.api.canteiro import CanteiroContainerTypeViewSet, CanteiroInstallationReferenceViewSet
from sicro.api.optimized_viewsets import (
    CompositionActivityViewSet,
    EquipmentCalculationViewSet,
    WorkmanCalculationViewSet,
    MaterialCalculationViewSet,
    TransportCalculationViewSet,
)


router = routers.SimpleRouter()
router.register(
    r"canteiros/tipos-conteiner",
    CanteiroContainerTypeViewSet,
    basename="canteiro-container-type",
)
router.register(
    r"canteiros/instalacoes",
    CanteiroInstallationReferenceViewSet,
    basename="canteiro-installation-reference",
)
router.register(
    r'arquivos-base',
    SourceFileViewSet,
    basename='SourceFile'
    )
router.register(
    r'itens',
    GenericItemViewSet,
    basename='GenericItem'
    )
router.register(
    r'itens-composicoes',
    CompositionItemViewSet,
    basename='CompositionItem'
    )
router.register(
    r'itens-equipamentos',
    EquipmentItemViewSet,
    basename='EquipmentItem'
    )
router.register(
    r'itens-mao-de-obra',
    WorkmanItemViewSet,
    basename='WorkmanItem'
    )
router.register(
    r'itens-materiais',
    MaterialItemViewSet,
    basename='MaterialItem'
    )
router.register(
    r'unidades',
    UnitViewSet,
    basename='Unit'
    )
router.register(
    r'valores-monetarios',
    MonetaryValueViewSet,
    basename='MonetaryValue'
    )
router.register(
    r'composicoes',
    CompositionViewSet,
    basename='Composition'
    )

router.register(
    r'massas-unitarias',
    UnitMassViewSet,
    basename='UnitMass'
    )


router.register(
    r"compositions/activities",
    CompositionActivityViewSet,
    basename="composition-activity",
)
router.register(
    r"compositions/equipments",
    EquipmentCalculationViewSet,
    basename="composition-equipment",
)
router.register(
    r"compositions/workmen",
    WorkmanCalculationViewSet,
    basename="composition-workman",
)
router.register(
    r"compositions/materials",
    MaterialCalculationViewSet,
    basename="composition-material",
)
router.register(
    r"compositions/transports",
    TransportCalculationViewSet,
    basename="composition-transport",
)

urlpatterns = router.urls
