"""
Gravação dos registros dos parsers nos models do core.

Reproduz, passo a passo, a gravação dos sintéticos do caminho antigo
(`FileXlsxProcessor` em core/usefuls/processing_file.py, removido na
fase 7):

1. unidades (`UnitPreparer`: get_or_create por linha);
2. itens por código (`GenericItemPreparer`);
3. descrições, com o grupo do arquivo (`GenericDescriptionPreparer`);
4. ligações item ↔ arquivo, descrição ↔ arquivo e descrição ↔ item
   (`SourceFilePreparer`);
5. valores monetários (`MonetaryValuePreparer`), com sistema NA para
   materiais e o do arquivo para os demais.

Todos os `bulk_create` usam `ignore_conflicts=True`, como hoje: o que já
existe fica como está, e linhas repetidas no arquivo valem pela primeira
ocorrência. A diferença está na forma: cada passo faz um `bulk_create`
e, no máximo, uma consulta, em vez de uma consulta por linha.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sicro.models import (
    AuxiliaryActivityItem,
    Composition,
    EquipmentItem,
    GenericDescription,
    GenericItem,
    MaterialItem,
    MonetaryValue,
    SourceFile,
    TransportItem,
    Unit,
    WorkmanItem,
)
from structures.choices import (
    AUXILIAR,
    COMPOSICAO,
    EQUIPAMENTO,
    MAODEOBRA,
    MATERIAL,
    NAO_APLICAVEL,
    SINTETICO,
    TRANSPORT_KINDS,
)
from structures.records import SourceRef
from structures.result import ParseIssue, ParseResult


@dataclass(frozen=True)
class SyntheticCounts:
    items: int
    descriptions: int
    monetary_values: int


def description_group(type_file: str) -> str:
    """Grupo gravado na descrição: CO para o SI, o próprio tipo para os demais."""
    return COMPOSICAO if type_file == SINTETICO else type_file


def write_synthetic(result: ParseResult, source_file: SourceFile) -> SyntheticCounts:
    items = result.items
    group = description_group(result.type_file)

    # Ordem da primeira ocorrência, sem repetição (dict preserva a ordem).
    unit_names = list(dict.fromkeys(item.unit for item in items))
    codes = list(dict.fromkeys(item.code for item in items))
    texts = list(dict.fromkeys(item.description for item in items))

    # 1. Unidades
    Unit.objects.bulk_create([Unit(unit=name) for name in unit_names], ignore_conflicts=True)
    units = Unit.objects.in_bulk(unit_names, field_name="unit")

    # 2. Itens
    GenericItem.objects.bulk_create([GenericItem(code=code) for code in codes], ignore_conflicts=True)
    generic_items = GenericItem.objects.in_bulk(codes, field_name="code")

    # 3. Descrições. Uma descrição já gravada por outro arquivo (com outro
    # grupo) é reaproveitada sem mudar o grupo, como hoje.
    GenericDescription.objects.bulk_create(
        [GenericDescription(description=text, group=group) for text in texts], ignore_conflicts=True
    )
    descriptions = GenericDescription.objects.in_bulk(texts, field_name="description")

    # 4. Ligações
    item_source = GenericItem.source_files.through
    item_source.objects.bulk_create(
        [item_source(genericitem_id=generic_items[code].pk, sourcefile_id=source_file.pk) for code in codes],
        ignore_conflicts=True,
    )
    description_source = GenericDescription.source_files.through
    description_source.objects.bulk_create(
        [
            description_source(genericdescription_id=descriptions[text].pk, sourcefile_id=source_file.pk)
            for text in texts
        ],
        ignore_conflicts=True,
    )
    description_item = GenericDescription.generic_items.through
    pairs = dict.fromkeys((descriptions[i.description].pk, generic_items[i.code].pk) for i in items)
    description_item.objects.bulk_create(
        [description_item(genericdescription_id=d, genericitem_id=g) for d, g in pairs],
        ignore_conflicts=True,
    )

    # 5. Valores monetários
    values = [
        MonetaryValue(
            generic_item=generic_items[record.code],
            source_file=source_file,
            type_system=NAO_APLICAVEL if record.group == MATERIAL else source_file.type_system,
            unit=units[record.unit],
            monetary_value=record.value,
            classification=record.classification,
            group=record.group,
        )
        for record in result.monetary_values
    ]
    MonetaryValue.objects.bulk_create(values, ignore_conflicts=True)

    return SyntheticCounts(items=len(codes), descriptions=len(texts), monetary_values=len(values))


# ----------------------------------------------------------------------
# Analítico
# ----------------------------------------------------------------------
#
# Reproduz BasicDataCompositionPreparer e AllocationPreparer
# (core/usefuls/processing_file.py) e os Input*Preparer
# (core/usefuls/data_structure.py), ambos removidos na fase 7, com as
# mesmas consultas:
#
# 1. composições: item do SI da data-base, descrição da data-base pelo
#    texto, unidade pelo nome; bulk_create com ignore_conflicts;
# 2. a composição de cada código é a do cabeçalho deste arquivo (chave
#    única: item, unidade, FIC, produção e grupo), e só ela é ligada ao
#    arquivo;
# 3. cada insumo recebe o item e a (última) descrição do item na
#    data-base; equipamentos sempre com a unidade "h";
# 4. bulk_create por tipo de insumo, com ignore_conflicts;
# 5. só os insumos que estão neste arquivo são ligados a ele.
#
# Composição e insumo iguais em dois meses são um registro só, ligado aos
# dois arquivos; o que muda de um mês para o outro vira outro registro.
# Assim a estrutura de uma data-base é exatamente a dos registros ligados
# ao analítico dela, sem insumos de outros meses.


INPUT_MODELS = {
    EQUIPAMENTO: EquipmentItem,
    MAODEOBRA: WorkmanItem,
    MATERIAL: MaterialItem,
    AUXILIAR: AuxiliaryActivityItem,
}


@dataclass(frozen=True)
class AnalyticLookups:
    units: dict
    composition_items: dict  # itens do SI da data-base, por código
    descriptions: dict  # descrições da data-base, por texto
    code_and_description: dict  # código -> (item, descrição), itens da data-base


def load_analytic_lookups(source_file: SourceFile) -> AnalyticLookups:
    data_base = source_file.data_base
    code_and_description = {}
    items = GenericItem.objects.filter(source_files__data_base=data_base).prefetch_related("descriptions")
    for item in items:
        for description in item.descriptions.all():
            code_and_description[item.code] = (item, description)
    return AnalyticLookups(
        units=Unit.objects.in_bulk(field_name="unit"),
        composition_items=GenericItem.objects.filter(
            source_files__data_base=data_base, source_files__type_file=SINTETICO
        ).in_bulk(field_name="code"),
        descriptions=GenericDescription.objects.filter(source_files__data_base=data_base).in_bulk(
            field_name="description"
        ),
        code_and_description=code_and_description,
    )


def missing_for_analytic(result: ParseResult, lookups: AnalyticLookups) -> list[ParseIssue]:
    """
    O que o analítico cita e a data-base não tem. O caminho antigo parava
    com KeyError no meio da gravação; aqui o arquivo é recusado antes.
    """
    return [issue for issues in missing_by_composition(result, lookups).values() for issue in issues]


def missing_by_composition(result: ParseResult, lookups: AnalyticLookups) -> dict[str, list[ParseIssue]]:
    """`missing_for_analytic`, separado pela composição que tem o problema."""
    found: dict[str, list[ParseIssue]] = {}

    for composition in result.compositions:
        issues: list[ParseIssue] = []

        def missing(message: str, origin: SourceRef | None, issues=issues, code=composition.code) -> None:
            issues.append(ParseIssue.error(message, origin=origin, subject=code))

        if composition.code not in lookups.composition_items:
            missing(f"composição {composition.code} não está no sintético de composições da data-base", composition.origin)
        if composition.description not in lookups.descriptions:
            missing(f"composição {composition.code}: descrição não encontrada na data-base", composition.origin)
        if composition.unit not in lookups.units:
            missing(f"composição {composition.code}: unidade {composition.unit!r} não cadastrada", composition.origin)
        for record in composition.inputs:
            for label, code in (("insumo", record.code), ("item transportado", record.proprietary_code)):
                if code is not None and code not in lookups.code_and_description:
                    missing(
                        f"composição {composition.code}: {label} {code} ({record.kind}) não existe na data-base",
                        record.origin,
                    )
            if record.unit not in lookups.units:
                missing(f"composição {composition.code}: unidade {record.unit!r} não cadastrada", record.origin)
        if issues:
            found.setdefault(composition.code, []).extend(issues)
    return found


@dataclass(frozen=True)
class AnalyticCounts:
    compositions: int
    inputs: dict


def write_analytic(result: ParseResult, source_file: SourceFile, lookups: AnalyticLookups) -> AnalyticCounts:
    data_base = source_file.data_base

    # 1. Composições
    Composition.objects.bulk_create(
        [
            Composition(
                generic_item=lookups.composition_items[c.code],
                generic_description=lookups.descriptions[c.description],
                unit=lookups.units[c.unit],
                fic=c.fic,
                production=c.production,
                composition_group=c.group,
            )
            for c in result.compositions
        ],
        ignore_conflicts=True,
    )

    # 2. Composição de cada código: a do cabeçalho deste arquivo
    header_keys = {
        c.code: (
            lookups.composition_items[c.code].pk,
            lookups.units[c.unit].pk,
            _decimal(c.fic),
            _decimal(c.production),
            c.group,
        )
        for c in result.compositions
    }
    candidates = Composition.objects.filter(
        generic_item__in={key[0] for key in header_keys.values()}
    )
    by_key = {
        (
            composition.generic_item_id,
            composition.unit_id,
            _decimal(composition.fic),
            _decimal(composition.production),
            composition.composition_group,
        ): composition
        for composition in candidates
    }
    by_code = {code: by_key[key] for code, key in header_keys.items()}

    through = Composition.source_files.through
    through.objects.bulk_create(
        [through(composition_id=c.pk, sourcefile_id=source_file.pk) for c in set(by_code.values())],
        ignore_conflicts=True,
    )

    # 3 e 4. Insumos, por tipo, na ordem do arquivo
    buckets: dict[str, list] = {EQUIPAMENTO: [], MAODEOBRA: [], MATERIAL: [], AUXILIAR: [], "TRANSPORT": []}
    for c in result.compositions:
        composition = by_code[c.code]
        for record in c.inputs:
            item, description = lookups.code_and_description[record.code]
            fields = dict(
                composition=composition,
                generic_item=item,
                generic_description=description,
                input_group=record.kind,
                input_quantity=record.quantity,
                unit=lookups.units[record.unit],
            )
            if record.kind == EQUIPAMENTO:
                buckets[EQUIPAMENTO].append(EquipmentItem(input_use=record.use, **fields))
            elif record.kind in TRANSPORT_KINDS:
                proprietary = lookups.code_and_description[record.proprietary_code][0]
                buckets["TRANSPORT"].append(TransportItem(proprietary_item=proprietary, **fields))
            else:
                buckets[record.kind].append(INPUT_MODELS[record.kind](**fields))

    models_in_order = [*INPUT_MODELS.items(), ("TRANSPORT", TransportItem)]
    for kind, model in models_in_order:
        model.objects.bulk_create(buckets[kind], ignore_conflicts=True)

    # 5. Ligação ao arquivo só dos insumos que estão nele
    composition_pks = {c.pk for c in by_code.values()}
    for kind, model in models_in_order:
        fields = _input_key_fields(model)
        wanted = {_input_key(fields, [getattr(obj, field) for field in fields]) for obj in buckets[kind]}
        pks = [
            pk
            for pk, *values in model.objects.filter(composition__in=composition_pks).values_list("pk", *fields)
            if _input_key(fields, values) in wanted
        ]
        input_through = model.source_files.through
        field_name = f"{model._meta.model_name}_id"
        input_through.objects.bulk_create(
            [input_through(**{field_name: pk, "sourcefile_id": source_file.pk}) for pk in set(pks)],
            ignore_conflicts=True,
        )

    return AnalyticCounts(
        compositions=len(result.compositions),
        inputs={kind: len(bucket) for kind, bucket in buckets.items()},
    )


def _input_key_fields(model) -> tuple[str, ...]:
    """Campos da chave única do insumo (ver UniqueConstraint de cada model)."""
    fields = ("composition_id", "generic_item_id", "input_quantity")
    if model is EquipmentItem:
        return fields + ("input_use",)
    if model is TransportItem:
        return fields + ("proprietary_item_id",)
    return fields


_PLACES = Decimal("0.00001")


def _decimal(value) -> Decimal | None:
    """Valor como fica gravado: DecimalField com 5 casas."""
    if value is None:
        return None
    return Decimal(str(value)).quantize(_PLACES)


_DECIMAL_KEY_FIELDS = {"input_quantity", "input_use"}


def _input_key(fields, values) -> tuple:
    """Chave comparável: quantidade e utilização com 5 casas, como no banco."""
    return tuple(
        _decimal(value) if field in _DECIMAL_KEY_FIELDS else value
        for field, value in zip(fields, values)
    )
