"""
Leitura dos preços ANP de produtos asfálticos.

    GET /precos-asfalticos-produtos/   produtos, com as grafias e os materiais SICRO
    GET /precos-asfalticos-sicro-materiais/
                                       a correspondência material SICRO ↔ produto ANP
                                       (filtros: sicro_code, product)
    GET /precos-asfalticos-revisoes/   preços que uma planilha posterior mudou (filtros:
                                       product, scope, locality e os de mês)
    GET /precos-asfalticos-publicacoes/
                                       planilhas recebidas: situação, abrangência, meses,
                                       contagens, resumo e problemas (filtros: status, scope)
    GET /precos-asfalticos/            preços da ANP em R$/kg (filtros: product, name, scope,
                                       locality, month, month_after, month_before)
    GET /origens-asfalticas/           refinarias e distribuidoras (admin): UF, materiais SICRO
                                       fornecidos (vazio = todos), ativa (filtros: id, id__in,
                                       uf, uf__in, active)
    GET /aliquotas-icms-interestaduais/ grafo do ICMS: alíquota (%) de cada par origem →
                                       destino (27 × 27 UFs; filtros: origin_uf, destination_uf);
                                       internal = origem igual ao destino; sem alíquota, rate null
    GET /aliquotas-icms/               alíquota interna (%) de cada UF, a diagonal do grafo
                                       (filtro: uf)
    GET /precos-asfalticos-sicro/      os mesmos preços pela descrição do SICRO, na unidade do
                                       SICRO (R$/t): um registro por material SICRO, local e mês
                                       (filtros: sicro_code, scope, locality, month, month_after,
                                       month_before)

scope: UF ou RG (região). locality: sigla da UF, ou N, NE, CO, SE, S e BR
(Brasil). Meses como 2025-03-01. Preços sem ICMS, PIS/Pasep e Cofins,
à vista e sem frete (notas da ANP). Somente leitura: quem grava é o
worker, ao processar as planilhas enviadas pelo admin (anp.jobs).
"""

from __future__ import annotations

from decimal import Decimal

import django_filters
from django.db.models import F
from rest_framework import serializers, viewsets

from security.permissions import read_scope

from anp.models import (
    AsphaltPrice,
    AsphaltPriceRevision,
    AsphaltProduct,
    AsphaltOrigin,
    IcmsRate,
    PricePublication,
    SicroAsphaltMaterial,
)
from core.api import PublicationSerializer

UNIT_FACTORS = {"t": Decimal("1000"), "kg": Decimal("1")}


# Leitura: token do manifold-api com o scope anp:read.
AnpRead = read_scope("anp")

class SicroMaterialSerializer(serializers.ModelSerializer):
    class Meta:
        model = SicroAsphaltMaterial
        fields = ["sicro_code", "sicro_description", "sicro_unit"]


class AsphaltProductSerializer(serializers.ModelSerializer):
    aliases = serializers.SlugRelatedField(many=True, read_only=True, slug_field="normalized_label")
    sicro_materials = SicroMaterialSerializer(many=True, read_only=True)

    class Meta:
        model = AsphaltProduct
        fields = ["id", "name", "discontinued_after", "notes", "aliases", "sicro_materials"]


class AsphaltProductViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AnpRead]
    serializer_class = AsphaltProductSerializer
    filterset_fields = {"name": ["icontains"]}

    def get_queryset(self):
        return AsphaltProduct.objects.prefetch_related("aliases", "sicro_materials").order_by("name")


class CharInFilter(django_filters.BaseInFilter, django_filters.CharFilter):
    """Vários valores separados por vírgula: locality__in=GO,DF,MG."""


class PeriodFilter(django_filters.FilterSet):
    scope = django_filters.CharFilter()
    locality = django_filters.CharFilter(lookup_expr="iexact")
    # Várias UFs ou regiões numa consulta (o budget-engine pede todas as
    # origens dos materiais asfálticos de uma vez).
    locality__in = CharInFilter(field_name="locality", lookup_expr="in")
    month = django_filters.DateFilter()
    month_after = django_filters.DateFilter(field_name="month", lookup_expr="gte")
    month_before = django_filters.DateFilter(field_name="month", lookup_expr="lte")


class AsphaltPriceSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = AsphaltPrice
        fields = ["id", "product", "name", "scope", "locality", "month", "price"]


class AsphaltPriceFilter(PeriodFilter):
    name = django_filters.CharFilter(field_name="product__name", lookup_expr="icontains")

    class Meta:
        model = AsphaltPrice
        fields = ["product", "name", "scope", "locality", "locality__in", "month", "month_after", "month_before"]


class AsphaltPriceViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AnpRead]
    serializer_class = AsphaltPriceSerializer
    filterset_class = AsphaltPriceFilter

    def get_queryset(self):
        return AsphaltPrice.objects.select_related("product").order_by("product", "scope", "locality", "month")


class SicroPriceSerializer(serializers.Serializer):
    sicro_code = serializers.CharField()
    sicro_description = serializers.CharField()
    sicro_unit = serializers.CharField()
    price = serializers.SerializerMethodField(help_text="Preço na unidade do SICRO (R$/t para 't').")
    scope = serializers.CharField()
    locality = serializers.CharField()
    month = serializers.DateField()
    anp_product = serializers.CharField(source="product.name")
    anp_price_per_kg = serializers.DecimalField(source="price", max_digits=12, decimal_places=6)

    def get_price(self, obj) -> str | None:
        factor = UNIT_FACTORS.get(obj.sicro_unit)
        return None if factor is None else f"{(obj.price * factor).quantize(Decimal('0.0001'))}"


class SicroPriceFilter(PeriodFilter):
    sicro_code = django_filters.CharFilter(lookup_expr="iexact")


class SicroPriceViewSet(viewsets.ReadOnlyModelViewSet):
    """Preço ANP com a descrição do SICRO: uma linha por material SICRO, local e mês."""

    permission_classes = [AnpRead]
    serializer_class = SicroPriceSerializer
    filterset_class = SicroPriceFilter

    def get_queryset(self):
        materials = "product__sicro_materials__"
        return (
            AsphaltPrice.objects.select_related("product")
            .annotate(
                sicro_code=F(materials + "sicro_code"),
                sicro_description=F(materials + "sicro_description"),
                sicro_unit=F(materials + "sicro_unit"),
            )
            .filter(sicro_code__isnull=False)
            .order_by("sicro_code", "scope", "locality", "month")
        )


class SicroMaterialListSerializer(serializers.ModelSerializer):
    anp_product = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = SicroAsphaltMaterial
        fields = ["id", "sicro_code", "sicro_description", "sicro_unit", "product", "anp_product"]


class SicroMaterialViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AnpRead]
    serializer_class = SicroMaterialListSerializer
    filterset_fields = {"sicro_code": ["exact", "iexact"], "product": ["exact"]}

    def get_queryset(self):
        return SicroAsphaltMaterial.objects.select_related("product").order_by("sicro_code")


class AsphaltPriceRevisionSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = AsphaltPriceRevision
        fields = [
            "id", "product", "name", "scope", "locality", "month", "old_price", "new_price", "publication",
            "revised_at",
        ]  # fmt: skip


class AsphaltPriceRevisionFilter(PeriodFilter):
    class Meta:
        model = AsphaltPriceRevision
        fields = ["product", "scope", "locality", "month", "month_after", "month_before", "publication"]


class AsphaltPriceRevisionViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AnpRead]
    serializer_class = AsphaltPriceRevisionSerializer
    filterset_class = AsphaltPriceRevisionFilter

    def get_queryset(self):
        return AsphaltPriceRevision.objects.select_related("product").order_by("-revised_at", "-pk")


class PricePublicationSerializer(PublicationSerializer):
    class Meta:
        model = PricePublication
        fields = PublicationSerializer.publication_fields + ["scope", "missing_count"]


class PricePublicationViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [AnpRead]
    serializer_class = PricePublicationSerializer
    filterset_fields = ["status", "scope"]

    def get_queryset(self):
        return PricePublication.objects.select_related("upload").order_by("-pk")


class IcmsRouteSerializer(serializers.ModelSerializer):
    internal = serializers.BooleanField(read_only=True, help_text="Origem = destino (alíquota interna).")

    class Meta:
        model = IcmsRate
        fields = ["origin_uf", "destination_uf", "internal", "rate", "notes", "updated_at"]


class IcmsRouteViewSet(viewsets.ReadOnlyModelViewSet):
    """Grafo do ICMS: uma aresta por par de UFs (729 linhas; sem paginação)."""

    permission_classes = [AnpRead]
    serializer_class = IcmsRouteSerializer
    pagination_class = None
    filterset_fields = {
        "origin_uf": ["exact", "iexact", "in"],
        "destination_uf": ["exact", "iexact", "in"],
    }

    def get_queryset(self):
        return IcmsRate.objects.order_by("origin_uf", "destination_uf")


class IcmsRateSerializer(serializers.ModelSerializer):
    uf = serializers.CharField(source="origin_uf", read_only=True)

    class Meta:
        model = IcmsRate
        fields = ["uf", "rate", "notes", "updated_at"]


class IcmsRateViewSet(viewsets.ReadOnlyModelViewSet):
    """Alíquota interna de cada UF: a diagonal do grafo (27 linhas; sem paginação).

    Mantida para quem ainda lê o ICMS por UF; o grafo completo está em
    /aliquotas-icms-interestaduais/.
    """

    permission_classes = [AnpRead]
    serializer_class = IcmsRateSerializer
    pagination_class = None
    filterset_fields = {"origin_uf": ["exact", "in"]}

    def get_queryset(self):
        queryset = IcmsRate.objects.filter(origin_uf=F("destination_uf")).order_by("origin_uf")
        # Compatível com o filtro antigo (?uf=GO, ?uf__in=GO,BA).
        params = self.request.query_params
        if params.get("uf"):
            queryset = queryset.filter(origin_uf__iexact=params["uf"])
        if params.get("uf__in"):
            queryset = queryset.filter(origin_uf__in=[uf.strip().upper() for uf in params["uf__in"].split(",")])
        return queryset


class AsphaltOriginSerializer(serializers.ModelSerializer):
    material_codes = serializers.SerializerMethodField(help_text="Códigos SICRO fornecidos; vazio = todos.")

    class Meta:
        model = AsphaltOrigin
        fields = [
            "id", "name", "kind", "code", "company", "municipality", "uf",
            "latitude", "longitude", "material_codes", "active", "notes",
        ]

    def get_material_codes(self, obj) -> list[str]:
        return sorted(material.sicro_code for material in obj.materials.all())


class AsphaltOriginViewSet(viewsets.ReadOnlyModelViewSet):
    """Refinarias e distribuidoras (poucas linhas; sem paginação)."""

    permission_classes = [AnpRead]
    serializer_class = AsphaltOriginSerializer
    pagination_class = None
    filterset_fields = {"id": ["exact", "in"], "uf": ["exact", "in"], "kind": ["exact", "in"], "active": ["exact"]}

    def get_queryset(self):
        return AsphaltOrigin.objects.prefetch_related("materials").order_by("uf", "municipality", "name")
