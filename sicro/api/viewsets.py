
from django.db.models import Prefetch
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from rest_framework.permissions import BasePermission, SAFE_METHODS

from rest_framework.viewsets import ModelViewSet
from sicro.models import SourceFile, Composition, EquipmentItem, WorkmanItem, MaterialItem, AuxiliaryActivityItem, TransportItem, GenericItem, GenericDescription, Unit, MonetaryValue
from sicro.api.serializers import SourceFileFullyDetailedSerializer, GenericItemSerializer, GenericDescriptionSerializer, UnitSerializer, MonetaryValueSerializer, CompositionSerializer, EquipmentItemSerializer, WorkmanItemSerializer, MaterialItemSerializer, AuxiliaryActivityItemSerializer, TransportItemSerializer
from sicro.api.filters import (
    CompositionFilter,
    GenericDescriptionFilter,
    GenericItemFilter,
    MonetaryValueFilter,
    SourceFileFilter,
    items_in_group,
)
from sicro.usefuls.choices import *

from sicro.api.pagination import MonetaryValuePagination
from security.permissions import read_scope


# Leitura do catálogo: token do manifold-api com o scope sicro:read.
SicroRead = read_scope("sicro")


class ReadOnly(BasePermission):

    def has_permission(self, request, view):
        return request.method in SAFE_METHODS
       

class SourceFileViewSet(ModelViewSet):

    serializer_class = SourceFileFullyDetailedSerializer
    permission_classes = [ReadOnly, SicroRead]
    http_method_names = ['get', ]
    filter_backends = [
            filters.OrderingFilter,
            DjangoFilterBackend,
        ]
    ordering_fields = ['data_base', 'type_system']
    ordering = ['data_base', 'type_file']
    filterset_class = SourceFileFilter         
        
    def get_queryset(self):
        return SourceFile.objects.filter(status=True)


class GenericDescriptionViewSet(ModelViewSet):

    serializer_class = GenericDescriptionSerializer
    permission_classes = [ReadOnly, SicroRead]
    http_method_names = ['get', ]
    filter_backends = [
            filters.OrderingFilter,
            DjangoFilterBackend,
        ]
    ordering_fields = ['group', 'code', 'description']
    ordering = ['group', 'code', 'description']
    filterset_class = GenericDescriptionFilter

    def get_queryset(self):
        return GenericDescription.objects.prefetch_related('source_files').all()


class GenericItemViewSet(ModelViewSet):

    serializer_class = GenericItemSerializer
    permission_classes = [ReadOnly, SicroRead]
    http_method_names = ['get', ]
    filter_backends = [
            filters.OrderingFilter,
            DjangoFilterBackend,
        ]
    ordering_fields = ['code']
    ordering = ['code']
    filterset_class = GenericItemFilter

    def get_queryset(self):           
        return GenericItem.objects.prefetch_related('source_files').prefetch_related('descriptions').all()


class CompositionItemViewSet(ModelViewSet):

    serializer_class = GenericItemSerializer
    permission_classes = [ReadOnly, SicroRead]
    http_method_names = ['get', ]
    filter_backends = [
            filters.OrderingFilter,
            DjangoFilterBackend,
        ]
    ordering_fields = ['descriptions__group', 'code']
    ordering = ['descriptions__group', 'code']
    filterset_class = GenericItemFilter

    def get_queryset(self):           
        return items_in_group(
            GenericItem.objects.prefetch_related('source_files').prefetch_related('descriptions'),
            COMPOSICAO,
        )


class EquipmentItemViewSet(ModelViewSet):

    serializer_class = GenericItemSerializer
    permission_classes = [ReadOnly, SicroRead]
    http_method_names = ['get', ]
    filter_backends = [
            filters.OrderingFilter,
            DjangoFilterBackend,
        ]
    ordering_fields = ['descriptions__group', 'code']
    ordering = ['descriptions__group', 'code']
    filterset_class = GenericItemFilter

    def get_queryset(self):           
        return GenericItem.objects.prefetch_related('source_files').prefetch_related('descriptions').filter(descriptions__group=EQUIPAMENTO)


class WorkmanItemViewSet(ModelViewSet):

    serializer_class = GenericItemSerializer
    permission_classes = [ReadOnly, SicroRead]
    http_method_names = ['get', ]
    filter_backends = [
            filters.OrderingFilter,
            DjangoFilterBackend,
        ]
    ordering_fields = ['descriptions__group', 'code']
    ordering = ['descriptions__group', 'code']
    filterset_class = GenericItemFilter

    def get_queryset(self):           
        return GenericItem.objects.prefetch_related('source_files').prefetch_related('descriptions').filter(descriptions__group=MAODEOBRA)


class MaterialItemViewSet(ModelViewSet):

    serializer_class = GenericItemSerializer
    permission_classes = [ReadOnly, SicroRead]
    http_method_names = ['get', ]
    filter_backends = [
            filters.OrderingFilter,
            DjangoFilterBackend,
        ]
    ordering_fields = ['descriptions__group', 'code']
    ordering = ['descriptions__group', 'code']
    filterset_class = GenericItemFilter

    def get_queryset(self):           
        return GenericItem.objects.prefetch_related('source_files').prefetch_related('descriptions').filter(descriptions__group=MATERIAL)
    

class UnitViewSet(ModelViewSet):

    serializer_class = UnitSerializer
    permission_classes = [ReadOnly, SicroRead]
    http_method_names = ['get', ]
    filter_backends = [
            filters.OrderingFilter,
            DjangoFilterBackend,
        ]
    ordering_fields = ['unit']
    ordering = ['unit']

    def get_queryset(self):           
        return Unit.objects.all()

class MonetaryValueViewSet(ModelViewSet):


    serializer_class = MonetaryValueSerializer
    permission_classes = [ReadOnly, SicroRead]
    http_method_names = ['get', ]
    pagination_class = MonetaryValuePagination
    filter_backends = [
            filters.OrderingFilter,
            DjangoFilterBackend,
        ]
    ordering_fields = ['generic_item', 'unit']
    ordering = ['generic_item', 'unit']
    filterset_class = MonetaryValueFilter

    def get_queryset(self):
        # A descrição de cada valor vem das descrições do item, por data-base.
        queryset = MonetaryValue.objects.select_related(
            'source_file', 'generic_item', 'unit',
        ).prefetch_related(
            'generic_item__descriptions__source_files',
        )

        data_base = self.request.GET.get('source_files__data_base')

        if data_base:
            return queryset.filter(
                source_file__data_base=data_base
            )

        return queryset


class CompositionViewSet(ModelViewSet):

    serializer_class = CompositionSerializer
    permission_classes = [ReadOnly, SicroRead]
    http_method_names = ['get', ]
    filter_backends = [
            filters.OrderingFilter,
            DjangoFilterBackend,
        ]
    ordering_fields = ['composition_group',]
    ordering = ['composition_group',]
    filterset_class = CompositionFilter

    # Insumos aninhados na resposta: (relação, model, campos relacionados).
    NESTED_INPUTS = (
        ("equipments", EquipmentItem, ("generic_item", "generic_description", "unit")),
        ("workmen", WorkmanItem, ("generic_item", "generic_description", "unit")),
        ("materials", MaterialItem, ("generic_item", "generic_description", "unit")),
        ("activities", AuxiliaryActivityItem, ("generic_item", "generic_description", "unit")),
        ("transports", TransportItem, ("generic_item", "generic_description", "unit", "proprietary_item")),
    )

    def get_queryset(self):
        # O filtro data_base é do CompositionFilter; source_files__data_base
        # é o nome antigo, tratado aqui. Os dois limitam os insumos aninhados.
        legacy_data_base = self.request.GET.get("source_files__data_base")
        data_base = self.request.GET.get("data_base") or legacy_data_base

        queryset = Composition.objects.all()

        if legacy_data_base:
            queryset = queryset.filter(
                source_files__data_base=legacy_data_base
            )

        return (
            queryset
            .select_related(
                "generic_item",
                "generic_description",
                "unit",
            )
            .prefetch_related(
                "source_files",
                *(
                    self._nested_inputs(relation, model, related, data_base)
                    for relation, model, related in self.NESTED_INPUTS
                ),
            )
        )

    @staticmethod
    def _nested_inputs(relation, model, related, data_base):
        """
        Insumos da composição. Com data-base, só os do analítico dela: a
        mesma composição pode estar em vários meses, cada um com os seus
        insumos.
        """
        inputs = model.objects.select_related(*related)

        if data_base:
            inputs = inputs.filter(source_files__data_base=data_base)

        return Prefetch(relation, queryset=inputs)