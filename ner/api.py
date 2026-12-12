"""
Estações pluviométricas do NER (DNIT 182/2018-PRO).

    GET /estacoes-pluviometricas/   todas as estações, sem paginação (são 82)
        filtros: code, code__in (lista separada por vírgula), state,
        municipality (contém), search (código, nome, município ou UF)

Somente leitura, com o scope ner:read. O budget-engine lê as estações por
aqui (pelo manifold) para calcular o NER.
"""

import django_filters
from django.db.models import Q
from rest_framework import serializers, viewsets

from ner.models import PluviometricStation
from security.permissions import read_scope

NerRead = read_scope("ner")


class PluviometricStationSerializer(serializers.ModelSerializer):
    class Meta:
        model = PluviometricStation
        fields = [
            "id", "code", "name", "municipality", "state", "operator",
            "latitude", "longitude", "nd", "nere", "norm_reference",
        ]  # fmt: skip


class PluviometricStationFilter(django_filters.FilterSet):
    code = django_filters.CharFilter()
    code__in = django_filters.BaseInFilter(field_name="code")
    state = django_filters.CharFilter(lookup_expr="iexact")
    municipality = django_filters.CharFilter(lookup_expr="icontains")
    search = django_filters.CharFilter(method="filter_search")

    class Meta:
        model = PluviometricStation
        fields = ["code", "code__in", "state", "municipality", "search"]

    def filter_search(self, queryset, name, value):
        value = value.strip()
        return queryset.filter(
            Q(code__icontains=value)
            | Q(name__icontains=value)
            | Q(municipality__icontains=value)
            | Q(state__iexact=value)
        )


class PluviometricStationViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [NerRead]
    serializer_class = PluviometricStationSerializer
    filterset_class = PluviometricStationFilter
    pagination_class = None
    # O SearchFilter global usaria o parâmetro search sem campos.
    filter_backends = [django_filters.rest_framework.DjangoFilterBackend]
    queryset = PluviometricStation.objects.order_by("code")
