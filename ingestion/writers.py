"""
Gravação dos registros dos parsers nos models do core.

Reproduz, passo a passo, a gravação dos sintéticos do caminho antigo
(`FileXlsxProcessor` em core/usefuls/processing_file.py):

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

from core.models import GenericDescription, GenericItem, MonetaryValue, SourceFile, Unit
from structures.choices import COMPOSICAO, MATERIAL, NAO_APLICAVEL, SINTETICO
from structures.result import ParseResult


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
