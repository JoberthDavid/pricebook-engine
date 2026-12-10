"""
Instantâneo do banco com chaves naturais.

Nenhum registro é identificado pela chave primária, que muda a cada
execução. Itens aparecem pelo código, descrições pelo texto, unidades
pelo símbolo e arquivos de origem pelo rótulo
`metodologia/UF/data-base/sistema/tipo`. Uma composição é identificada
por código, unidade, FIC, produção e grupo, os mesmos campos da sua
restrição de unicidade. Assim, um insumo associado à composição errada,
ou uma composição com FIC ou produção trocados (D4), aparece como
diferença.

Valores decimais viram texto (`str(Decimal)`), com as casas decimais
definidas pelo campo no model.
"""

from __future__ import annotations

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
from ingestion.reference.compare import FORMAT_VERSION, sort_records


def source_file_label(source_file: SourceFile) -> str:
    return "/".join(
        (
            source_file.methodology,
            source_file.uf,
            source_file.data_base.isoformat(),
            source_file.type_system,
            source_file.type_file,
        )
    )


def _decimal(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _code(item: GenericItem | None) -> str | None:
    return None if item is None else item.code


def _description(description: GenericDescription | None) -> str | None:
    return None if description is None else description.description


def _unit(unit: Unit | None) -> str | None:
    return None if unit is None else unit.unit


def composition_key(composition: Composition | None) -> list | None:
    if composition is None:
        return None
    return [
        _code(composition.generic_item),
        _unit(composition.unit),
        _decimal(composition.fic),
        _decimal(composition.production),
        composition.composition_group,
    ]


def _labels(related_manager, labels: dict[int, str]) -> list[str]:
    return sorted(labels[source_file.pk] for source_file in related_manager.all())


def _inputs(model, labels: dict[int, str], *, use: bool = False, proprietary: bool = False) -> list[dict]:
    related = [
        "composition__generic_item",
        "composition__unit",
        "generic_item",
        "generic_description",
        "unit",
    ]
    if proprietary:
        related.append("proprietary_item")

    records = []
    for row in model.objects.select_related(*related).prefetch_related("source_files"):
        record = {
            "composition": composition_key(row.composition),
            "code": _code(row.generic_item),
            "description": _description(row.generic_description),
            "unit": _unit(row.unit),
            "quantity": _decimal(row.input_quantity),
            "group": row.input_group,
            "source_files": _labels(row.source_files, labels),
        }
        if use:
            record["use"] = _decimal(row.input_use)
        if proprietary:
            record["proprietary"] = _code(row.proprietary_item)
        records.append(record)
    return sort_records(records)


def take_snapshot() -> dict:
    """Instantâneo de todo o banco de dados de teste."""
    source_files = list(SourceFile.objects.all())
    labels = {source_file.pk: source_file_label(source_file) for source_file in source_files}

    snapshot: dict = {"format_version": FORMAT_VERSION}

    snapshot["source_files"] = sort_records(
        [{"label": labels[sf.pk], "status": sf.status} for sf in source_files]
    )

    snapshot["units"] = sort_records(
        [{"unit": u.unit, "dimensional": u.dimensional} for u in Unit.objects.all()]
    )

    snapshot["items"] = sort_records(
        [
            {
                "code": item.code,
                "source_files": _labels(item.source_files, labels),
                "descriptions": sorted(
                    [d.group, d.description] for d in item.descriptions.all()
                ),
            }
            for item in GenericItem.objects.prefetch_related("source_files", "descriptions")
        ]
    )

    snapshot["descriptions"] = sort_records(
        [
            {
                "description": d.description,
                "group": d.group,
                "source_files": _labels(d.source_files, labels),
            }
            for d in GenericDescription.objects.prefetch_related("source_files")
        ]
    )

    snapshot["monetary_values"] = sort_records(
        [
            {
                "code": _code(mv.generic_item),
                "source_file": None if mv.source_file is None else labels[mv.source_file.pk],
                "unit": _unit(mv.unit),
                "value": _decimal(mv.monetary_value),
                "classification": mv.classification,
                "group": mv.group,
                "type_system": mv.type_system,
            }
            for mv in MonetaryValue.objects.select_related("generic_item", "source_file", "unit")
        ]
    )

    snapshot["compositions"] = sort_records(
        [
            {
                "key": composition_key(c),
                "description": _description(c.generic_description),
                "source_files": _labels(c.source_files, labels),
            }
            for c in Composition.objects.select_related(
                "generic_item", "generic_description", "unit"
            ).prefetch_related("source_files")
        ]
    )

    snapshot["equipment_inputs"] = _inputs(EquipmentItem, labels, use=True)
    snapshot["workman_inputs"] = _inputs(WorkmanItem, labels)
    snapshot["material_inputs"] = _inputs(MaterialItem, labels)
    snapshot["auxiliary_inputs"] = _inputs(AuxiliaryActivityItem, labels)
    snapshot["transport_inputs"] = _inputs(TransportItem, labels, proprietary=True)

    return snapshot
