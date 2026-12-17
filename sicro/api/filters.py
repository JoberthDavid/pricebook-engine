import django_filters
from django.db.models import Exists, OuterRef, Q

from sicro.models import (
SourceFile,
GenericItem,
GenericDescription,
MonetaryValue,
Composition,
)
from structures.choices import COMPOSICAO


def items_in_group(queryset, value: str):
    """Itens do grupo (CO, MA, MO, EQ...), pelo que o item é no SICRO.

    O grupo da descrição não basta: a descrição é única pelo texto e é
    reaproveitada entre itens, então um material cuja descrição é igual à
    de uma composição (M3502 "Mistura betuminosa") herdava o grupo CO e
    aparecia na busca de composições. Vale o grupo dos valores monetários
    do item (e, para CO, ter composição no analítico); o grupo da descrição
    só decide para itens sem nenhum valor monetário.
    """
    group = value.strip().upper()
    if not group:
        return queryset
    values = MonetaryValue.objects.filter(generic_item=OuterRef("pk"))
    condition = Q(Exists(values.filter(group__startswith=group))) | (
        ~Q(Exists(values)) & Q(descriptions__group__startswith=group)
    )
    if COMPOSICAO.startswith(group):
        condition |= Q(Exists(Composition.objects.filter(generic_item=OuterRef("pk"))))
    return queryset.filter(condition).distinct()

class SourceFileFilter(django_filters.FilterSet):
    """
    Filtros para arquivos-base.

    ```
    Os filtros existentes são preservados para manter
    compatibilidade com a API atual.

    Novas formas explícitas de consulta são disponibilizadas
    através dos sufixos:

        __exact
        __in
        __startswith
    """

    data_base = django_filters.DateFilter(
        field_name="data_base",
        lookup_expr="exact",
    )

    data_base__gte = django_filters.DateFilter(
        field_name="data_base",
        lookup_expr="gte",
    )

    data_base__lte = django_filters.DateFilter(
        field_name="data_base",
        lookup_expr="lte",
    )

    data_base__year__gte = django_filters.NumberFilter(
        field_name="data_base",
        lookup_expr="year__gte",
    )

    data_base__year__lte = django_filters.NumberFilter(
        field_name="data_base",
        lookup_expr="year__lte",
    )

    methodology = django_filters.CharFilter(
        field_name="methodology",
        lookup_expr="startswith",
    )

    methodology__exact = django_filters.CharFilter(
        field_name="methodology",
        lookup_expr="exact",
    )

    methodology__in = django_filters.BaseInFilter(
        field_name="methodology",
        lookup_expr="in",
    )

    methodology__startswith = django_filters.CharFilter(
        field_name="methodology",
        lookup_expr="startswith",
    )

    uf = django_filters.CharFilter(
        field_name="uf",
        lookup_expr="startswith",
    )

    uf__exact = django_filters.CharFilter(
        field_name="uf",
        lookup_expr="exact",
    )

    uf__in = django_filters.BaseInFilter(
        field_name="uf",
        lookup_expr="in",
    )

    uf__startswith = django_filters.CharFilter(
        field_name="uf",
        lookup_expr="startswith",
    )

    type_system = django_filters.CharFilter(
        field_name="type_system",
        lookup_expr="startswith",
    )

    type_system__exact = django_filters.CharFilter(
        field_name="type_system",
        lookup_expr="exact",
    )

    type_system__in = django_filters.BaseInFilter(
        field_name="type_system",
        lookup_expr="in",
    )

    type_system__startswith = django_filters.CharFilter(
        field_name="type_system",
        lookup_expr="startswith",
    )

    type_file = django_filters.CharFilter(
        field_name="type_file",
        lookup_expr="startswith",
    )

    type_file__exact = django_filters.CharFilter(
        field_name="type_file",
        lookup_expr="exact",
    )

    type_file__in = django_filters.BaseInFilter(
        field_name="type_file",
        lookup_expr="in",
    )

    type_file__startswith = django_filters.CharFilter(
        field_name="type_file",
        lookup_expr="startswith",
    )

    status = django_filters.BooleanFilter(
        field_name="status",
        lookup_expr="exact",
    )

    class Meta:
        model = SourceFile
        fields = [
            "data_base",
            "data_base__gte",
            "data_base__lte",
            "data_base__year__gte",
            "data_base__year__lte",
            "methodology",
            "methodology__exact",
            "methodology__in",
            "methodology__startswith",
            "uf",
            "uf__exact",
            "uf__in",
            "uf__startswith",
            "type_system",
            "type_system__exact",
            "type_system__in",
            "type_system__startswith",
            "type_file",
            "type_file__exact",
            "type_file__in",
            "type_file__startswith",
            "status",
        ]

class GenericItemFilter(django_filters.FilterSet):

    source_files = django_filters.DateFilter(
        field_name="source_files__data_base",
        lookup_expr="exact",
    )

    code = django_filters.CharFilter(
        lookup_expr="startswith",
    )

    # Códigos exatos, separados por vírgula: o eng-app busca de uma vez as
    # descrições das composições de um orçamento.
    code__in = django_filters.BaseInFilter(
        field_name="code",
        lookup_expr="in",
    )

    descriptions = django_filters.CharFilter(
        field_name="descriptions__description",
        lookup_expr="startswith",
    )

    # Grupo do item no SICRO (CO para composições), não só o da descrição:
    # ver items_in_group.
    descriptions__group = django_filters.CharFilter(
        method="filter_group",
    )

    # Busca em tempo real do eng-app: um só termo que casa com o
    # início do código ou com qualquer trecho da descrição, sem
    # diferenciar maiúsculas.
    search = django_filters.CharFilter(
        method="filter_search",
    )

    class Meta:
        model = GenericItem
        fields = [
            "source_files",
            "code",
            "code__in",
            "descriptions",
            "descriptions__group",
            "search",
        ]

    def filter_group(self, queryset, name, value):
        return items_in_group(queryset, value)

    def filter_search(self, queryset, name, value):
        term = value.strip()

        if not term:
            return queryset

        return queryset.filter(
            Q(code__istartswith=term)
            | Q(descriptions__description__icontains=term)
        ).distinct()


class GenericDescriptionFilter(django_filters.FilterSet):

    source_files = django_filters.DateFilter(
        field_name="source_files__data_base",
        lookup_expr="exact",
    )

    group = django_filters.CharFilter(
        lookup_expr="startswith",
    )

    generic_item = django_filters.CharFilter(
        field_name="generic_items__code",
        lookup_expr="startswith",
    )

    description = django_filters.CharFilter(
        lookup_expr="startswith",
    )

    class Meta:
        model = GenericDescription
        fields = [
            "source_files",
            "group",
            "generic_item",
            "description",
        ]


class MonetaryValueFilter(django_filters.FilterSet):
    """
    Filtros para valores monetários.

    ```
    Compatibilidade atual:

        generic_item=E
        generic_item=P98
        generic_item=M00

    continua significando busca por prefixo.

    Novos filtros:

        generic_item__exact
        generic_item__in
        generic_item__startswith

    O filtro `generic_item__in` é o principal recurso
    necessário para o motor de cálculo.
    """

    source_file = django_filters.DateFilter(
        field_name="source_file__data_base",
        lookup_expr="exact",
    )

    source_file__in = django_filters.BaseInFilter(
        field_name="source_file__data_base",
        lookup_expr="in",
    )

    # Os preços mudam por UF: sem este filtro, a consulta de um código numa
    # data-base traz os valores de todas as UFs ingeridas.
    source_file_uf = django_filters.CharFilter(
        field_name="source_file__uf",
        lookup_expr="exact",
    )

    type_system = django_filters.CharFilter(
        field_name="type_system",
        lookup_expr="startswith",
    )

    type_system__exact = django_filters.CharFilter(
        field_name="type_system",
        lookup_expr="exact",
    )

    type_system__in = django_filters.BaseInFilter(
        field_name="type_system",
        lookup_expr="in",
    )

    type_system__startswith = django_filters.CharFilter(
        field_name="type_system",
        lookup_expr="startswith",
    )

    classification = django_filters.CharFilter(
        field_name="classification",
        lookup_expr="startswith",
    )

    classification__exact = django_filters.CharFilter(
        field_name="classification",
        lookup_expr="exact",
    )

    classification__in = django_filters.BaseInFilter(
        field_name="classification",
        lookup_expr="in",
    )

    classification__startswith = django_filters.CharFilter(
        field_name="classification",
        lookup_expr="startswith",
    )

    group = django_filters.CharFilter(
        field_name="group",
        lookup_expr="startswith",
    )

    group__exact = django_filters.CharFilter(
        field_name="group",
        lookup_expr="exact",
    )

    group__in = django_filters.BaseInFilter(
        field_name="group",
        lookup_expr="in",
    )

    group__startswith = django_filters.CharFilter(
        field_name="group",
        lookup_expr="startswith",
    )

    generic_item = django_filters.CharFilter(
        field_name="generic_item__code",
        lookup_expr="startswith",
    )

    generic_item__exact = django_filters.CharFilter(
        field_name="generic_item__code",
        lookup_expr="exact",
    )

    generic_item__in = django_filters.BaseInFilter(
        field_name="generic_item__code",
        lookup_expr="in",
    )

    generic_item__startswith = django_filters.CharFilter(
        field_name="generic_item__code",
        lookup_expr="startswith",
    )

    unit = django_filters.CharFilter(
        field_name="unit__unit",
        lookup_expr="startswith",
    )

    unit__exact = django_filters.CharFilter(
        field_name="unit__unit",
        lookup_expr="exact",
    )

    unit__in = django_filters.BaseInFilter(
        field_name="unit__unit",
        lookup_expr="in",
    )

    unit__startswith = django_filters.CharFilter(
        field_name="unit__unit",
        lookup_expr="startswith",
    )

    # Busca da tela de materiais: código (prefixo) ou descrição (trecho).
    search = django_filters.CharFilter(
        method="filter_search",
    )

    class Meta:
        model = MonetaryValue
        fields = [
            "source_file",
            "source_file__in",
            "source_file_uf",
            "type_system",
            "type_system__exact",
            "type_system__in",
            "type_system__startswith",
            "classification",
            "classification__exact",
            "classification__in",
            "classification__startswith",
            "group",
            "group__exact",
            "group__in",
            "group__startswith",
            "generic_item",
            "generic_item__exact",
            "generic_item__in",
            "generic_item__startswith",
            "unit",
            "unit__exact",
            "unit__in",
            "unit__startswith",
            "search",
        ]

    def filter_search(self, queryset, name, value):
        term = value.strip()

        if not term:
            return queryset

        return queryset.filter(
            Q(generic_item__code__istartswith=term)
            | Q(generic_item__descriptions__description__icontains=term)
        ).distinct()


class CompositionFilter(django_filters.FilterSet):
    """
    Filtros para composições.

    ```
    Os comportamentos existentes são preservados e
    são acrescentadas formas explícitas de consulta.
    """

    data_base = django_filters.DateFilter(
        field_name="source_files__data_base",
        lookup_expr="exact",
    )

    composition_group = django_filters.CharFilter(
        field_name="composition_group",
        lookup_expr="startswith",
    )

    composition_group__exact = django_filters.CharFilter(
        field_name="composition_group",
        lookup_expr="exact",
    )

    composition_group__in = django_filters.BaseInFilter(
        field_name="composition_group",
        lookup_expr="in",
    )

    composition_group__startswith = django_filters.CharFilter(
        field_name="composition_group",
        lookup_expr="startswith",
    )

    generic_item__code = django_filters.CharFilter(
        field_name="generic_item__code",
        lookup_expr="exact",
    )

    generic_item__code__in = django_filters.BaseInFilter(
        field_name="generic_item__code",
        lookup_expr="in",
    )

    generic_item__code__startswith = django_filters.CharFilter(
        field_name="generic_item__code",
        lookup_expr="startswith",
    )

    generic_item = django_filters.CharFilter(
        field_name="generic_item__code",
        lookup_expr="exact",
    )

    generic_item__in = django_filters.BaseInFilter(
        field_name="generic_item__code",
        lookup_expr="in",
    )

    generic_item__startswith = django_filters.CharFilter(
        field_name="generic_item__code",
        lookup_expr="startswith",
    )

    generic_description__description = django_filters.CharFilter(
        field_name="generic_description__description",
        lookup_expr="startswith",
    )

    generic_description__description__exact = django_filters.CharFilter(
        field_name="generic_description__description",
        lookup_expr="exact",
    )

    generic_description__description__startswith = django_filters.CharFilter(
        field_name="generic_description__description",
        lookup_expr="startswith",
    )

    class Meta:
        model = Composition
        fields = [
            "data_base",
            "composition_group",
            "composition_group__exact",
            "composition_group__in",
            "composition_group__startswith",
            "generic_item__code",
            "generic_item__code__in",
            "generic_item__code__startswith",
            "generic_item",
            "generic_item__in",
            "generic_item__startswith",
            "generic_description__description",
            "generic_description__description__exact",
            "generic_description__description__startswith",
        ]