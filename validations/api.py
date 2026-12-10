"""
Leitura das validações das composições.

    GET /validacoes-composicoes/        lista (filtros: source_file, status,
                                        code, data_base, uf, type_system)
    GET /validacoes-composicoes/<id>/   detalhe

Somente leitura, aberta como o resto da API. Quem grava é o próprio
pricebook-engine, ao processar um pedido de validação (validations.jobs),
chamando o composition-engine pelo manifold-api.
"""

from __future__ import annotations

import django_filters
from rest_framework import serializers, viewsets

from security.permissions import read_scope

from validations.models import CompositionValidation


# Leitura: token do manifold-api com o scope validations:read.
ValidationsRead = read_scope("validations")

class CompositionValidationSerializer(serializers.ModelSerializer):
    code = serializers.CharField(source="composition.generic_item.code", read_only=True)
    data_base = serializers.DateField(source="source_file.data_base", read_only=True)
    uf = serializers.CharField(source="source_file.uf", read_only=True)
    type_system = serializers.CharField(source="source_file.type_system", read_only=True)

    class Meta:
        model = CompositionValidation
        fields = [
            "id", "composition", "code", "source_file", "data_base", "uf", "type_system", "status",
            "computed_cost", "reference_cost", "difference", "duration", "message", "request", "validated_at",
        ]  # fmt: skip


class CompositionValidationFilter(django_filters.FilterSet):
    code = django_filters.CharFilter(field_name="composition__generic_item__code")
    data_base = django_filters.DateFilter(field_name="source_file__data_base")
    uf = django_filters.CharFilter(field_name="source_file__uf")
    type_system = django_filters.CharFilter(field_name="source_file__type_system")

    class Meta:
        model = CompositionValidation
        fields = ["source_file", "status", "code", "data_base", "uf", "type_system"]


class CompositionValidationViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [ValidationsRead]
    serializer_class = CompositionValidationSerializer
    filterset_class = CompositionValidationFilter
    ordering = ["source_file", "composition"]

    def get_queryset(self):
        return CompositionValidation.objects.select_related("composition__generic_item", "source_file")
