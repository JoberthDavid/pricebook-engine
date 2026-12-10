"""
Validações das composições, gravadas pelo composition-engine.

    GET  /validacoes-composicoes/        lista (filtros: source_file, status,
                                         code, data_base, uf); aberto, como
                                         o resto da API
    POST /validacoes-composicoes/        grava os resultados de um analítico;
                                         exige o token do composition-engine

Corpo do POST:

    {
      "source_file": 12,              # id do sintético de composições (SI)
                                      # da UF e do sistema validados
      "engine_version": "1.4.0",
      "results": [
        {"code": "0307731", "status": "VA",
         "computed_cost": "15.12345", "reference_cost": "15.12345",
         "message": ""},
        ...
      ]
    }

A estrutura das composições (o analítico) é a mesma em todas as UFs; o
custo muda com os preços da UF e do sistema, que estão no SI. Por isso a
validação é ligada ao SI: uma por composição, mês, UF e sistema.

`status`: VA (validada), DI (divergente) ou ER (erro no cálculo). Cada
composição é achada pelo código entre as composições do analítico do
mesmo mês. Uma validação já existente para a mesma composição e o mesmo
SI é substituída (o composition-engine pode validar de novo). A diferença
é calculada aqui (calculado - referência).

Resposta: {"saved": 6045, "errors": [{"code": "9999999", "error": "..."}]}.
Códigos que não existem no analítico do mês vão para "errors" e não
impedem a gravação dos outros.

Autenticação do POST: cabeçalho `Authorization: Token <token>`, com o
token em COMPOSITION_ENGINE_TOKEN (variável de ambiente). Sem a variável,
a gravação fica desligada.
"""

from __future__ import annotations

import hmac

import django_filters
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response

from core.models import Composition, SourceFile
from core.usefuls.choices import ANALITICO, SINTETICO
from validations.models import CompositionValidation

MAX_RESULTS = 20_000  # o maior analítico conhecido tem ~6.400 composições


class CompositionEngineToken(BasePermission):
    """Leitura aberta; escrita só com o token do composition-engine."""

    message = "token do composition-engine ausente ou inválido"

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        expected = getattr(settings, "COMPOSITION_ENGINE_TOKEN", "")
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        return bool(expected) and scheme == "Token" and hmac.compare_digest(token.strip(), expected)


class CompositionValidationSerializer(serializers.ModelSerializer):
    code = serializers.CharField(source="composition.generic_item.code", read_only=True)
    data_base = serializers.DateField(source="source_file.data_base", read_only=True)
    uf = serializers.CharField(source="source_file.uf", read_only=True)
    type_system = serializers.CharField(source="source_file.type_system", read_only=True)

    class Meta:
        model = CompositionValidation
        fields = [
            "id", "composition", "code", "source_file", "data_base", "uf", "type_system", "status",
            "computed_cost", "reference_cost", "difference", "message", "engine_version", "validated_at",
        ]  # fmt: skip


class ResultSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=20)
    status = serializers.ChoiceField(choices=CompositionValidation.STATUSES)
    computed_cost = serializers.DecimalField(max_digits=18, decimal_places=5, required=False, allow_null=True)
    reference_cost = serializers.DecimalField(max_digits=18, decimal_places=5, required=False, allow_null=True)
    message = serializers.CharField(required=False, allow_blank=True, default="")


class BatchSerializer(serializers.Serializer):
    source_file = serializers.PrimaryKeyRelatedField(queryset=SourceFile.objects.all())
    engine_version = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    results = ResultSerializer(many=True, allow_empty=False, max_length=MAX_RESULTS)

    def validate_source_file(self, source_file):
        if source_file.type_file != SINTETICO:
            raise serializers.ValidationError(
                "informe o sintético de composições (type_file SI) da UF e do sistema validados"
            )
        return source_file


class CompositionValidationFilter(django_filters.FilterSet):
    code = django_filters.CharFilter(field_name="composition__generic_item__code")
    data_base = django_filters.DateFilter(field_name="source_file__data_base")
    uf = django_filters.CharFilter(field_name="source_file__uf")
    type_system = django_filters.CharFilter(field_name="source_file__type_system")

    class Meta:
        model = CompositionValidation
        fields = ["source_file", "status", "code", "data_base", "uf", "type_system"]


class CompositionValidationViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet
):
    serializer_class = CompositionValidationSerializer
    permission_classes = [CompositionEngineToken]
    filterset_class = CompositionValidationFilter
    ordering = ["source_file", "composition"]

    def get_queryset(self):
        return CompositionValidation.objects.select_related("composition__generic_item", "source_file")

    def create(self, request, *args, **kwargs):
        batch = BatchSerializer(data=request.data)
        batch.is_valid(raise_exception=True)
        source_file = batch.validated_data["source_file"]
        version = batch.validated_data["engine_version"]
        results = batch.validated_data["results"]

        # Composições do analítico do mesmo mês (a estrutura vale para todas as UFs).
        compositions = {
            composition.generic_item.code: composition
            for composition in Composition.objects.filter(
                source_files__methodology=source_file.methodology,
                source_files__data_base=source_file.data_base,
                source_files__type_file=ANALITICO,
                generic_item__code__in={r["code"] for r in results},
            )
            .select_related("generic_item")
            .distinct()
        }
        now = timezone.now()
        errors, rows, seen = [], [], set()
        for result in results:
            code = result["code"]
            composition = compositions.get(code)
            if composition is None:
                errors.append({"code": code, "error": "composição não encontrada no analítico do mês"})
                continue
            if code in seen:
                errors.append({"code": code, "error": "código repetido no envio; vale o primeiro"})
                continue
            seen.add(code)
            computed, reference = result.get("computed_cost"), result.get("reference_cost")
            rows.append(
                CompositionValidation(
                    composition=composition,
                    source_file=source_file,
                    status=result["status"],
                    computed_cost=computed,
                    reference_cost=reference,
                    difference=computed - reference if computed is not None and reference is not None else None,
                    message=result["message"],
                    engine_version=version,
                    validated_at=now,
                )
            )

        with transaction.atomic():
            CompositionValidation.objects.bulk_create(
                rows,
                batch_size=1000,
                update_conflicts=True,
                unique_fields=["composition", "source_file"],
                update_fields=[
                    "status", "computed_cost", "reference_cost", "difference", "message", "engine_version",
                    "validated_at",
                ],  # fmt: skip
            )
        return Response({"saved": len(rows), "errors": errors}, status=status.HTTP_200_OK)
