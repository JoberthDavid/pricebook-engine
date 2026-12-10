"""
Leitura dos índices de reajustamento.

    GET /indices-reajustamento/              séries (filtros: name, base_date, active)
    GET /indices-reajustamento/<id>/         uma série
    GET /indices-reajustamento-valores/      valores (filtros: index, name, base_date,
                                             month, month_after, month_before)

Somente leitura. Quem grava é o worker, ao processar os PDFs enviados
pelo admin (indices.jobs). Meses no formato AAAA-MM-01.
"""

from __future__ import annotations

import django_filters
from rest_framework import serializers, viewsets

from indices.models import AdjustmentIndex, AdjustmentIndexValue


class AdjustmentIndexSerializer(serializers.ModelSerializer):
    aliases = serializers.SlugRelatedField(many=True, read_only=True, slug_field="normalized_label")

    class Meta:
        model = AdjustmentIndex
        fields = ["id", "name", "base_date", "discontinued_after", "notes", "aliases"]


class AdjustmentIndexFilter(django_filters.FilterSet):
    name = django_filters.CharFilter(lookup_expr="icontains")
    active = django_filters.BooleanFilter(field_name="discontinued_after", lookup_expr="isnull")

    class Meta:
        model = AdjustmentIndex
        fields = ["name", "base_date", "active"]


class AdjustmentIndexViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AdjustmentIndexSerializer
    filterset_class = AdjustmentIndexFilter

    def get_queryset(self):
        return AdjustmentIndex.objects.prefetch_related("aliases").order_by("base_date", "name")


class AdjustmentIndexValueSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="index.name", read_only=True)
    base_date = serializers.DateField(source="index.base_date", read_only=True)

    class Meta:
        model = AdjustmentIndexValue
        fields = ["id", "index", "name", "base_date", "month", "value"]


class AdjustmentIndexValueFilter(django_filters.FilterSet):
    name = django_filters.CharFilter(field_name="index__name", lookup_expr="icontains")
    base_date = django_filters.DateFilter(field_name="index__base_date")
    month_after = django_filters.DateFilter(field_name="month", lookup_expr="gte")
    month_before = django_filters.DateFilter(field_name="month", lookup_expr="lte")

    class Meta:
        model = AdjustmentIndexValue
        fields = ["index", "name", "base_date", "month", "month_after", "month_before"]


class AdjustmentIndexValueViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AdjustmentIndexValueSerializer
    filterset_class = AdjustmentIndexValueFilter

    def get_queryset(self):
        return AdjustmentIndexValue.objects.select_related("index").order_by("index", "month")
