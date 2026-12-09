"""
Equivalência entre os parsers novos e a preparação antiga (pandas), linha
a linha, nas planilhas dos casos de referência.

Enquanto a fase 5 não liga os parsers à gravação, este é o teste que
garante que eles leem o mesmo que o caminho antigo. A fase 4 acrescenta
MA, MO e EQ.

Precisa do Django porque o caminho antigo importa os models.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from core.usefuls.synthetic_validator import prepare_synthetic_dataframe
from ingestion.reference.cases import discover_cases
from parsers import registry
from parsers.base import ParseContext
from parsers_sicro.synthetic import (
    SicroCompositionsParser,
    SicroEquipmentParser,
    SicroMaterialsParser,
    SicroWorkmenParser,
)

pytest.importorskip("python_calamine")

# Colunas do DataFrame antigo que viram valor monetário, por tipo, na
# ordem em que o parser novo gera os MonetaryValueRecord de cada linha.
MONETARY_COLUMNS = {
    "SI": [("monetary_value", "PC")],
    "MA": [("monetary_value", "CT")],
    "MO": [("monetary_value", "CT")],
    "EQ": [("productive_cost", "PR"), ("unproductive_cost", "IM")],
}
PARSED_TYPES = set(MONETARY_COLUMNS)

FILES = [
    (case, reference_file)
    for case in discover_cases()
    for reference_file in case.files
    if reference_file.type_file in PARSED_TYPES and case.locate(reference_file) is not None
]


def _old_values(content: bytes, type_file: str) -> list[tuple]:
    """(código, descrição, unidade, classificação, valor) por valor monetário."""
    data_frame = prepare_synthetic_dataframe(content, type_file).data_frame
    return [
        (row["code"], row["description"], row["unit"], classification, float(row[column]))
        for row in data_frame.to_dict("records")
        for column, classification in MONETARY_COLUMNS[type_file]
    ]


@pytest.mark.parametrize(
    "case, reference_file",
    FILES,
    ids=[f"{case.name}/{f.file}" for case, f in FILES],
)
def test_synthetic_parser_matches_old_preparation(case, reference_file):
    content = case.locate(reference_file).read_bytes()
    parser = registry.get(reference_file.methodology, reference_file.type_file)
    context = ParseContext(
        reference_file.methodology,
        reference_file.type_file,
        reference_file.uf,
        reference_file.type_system,
        reference_file.data_base,
    )

    result = parser.parse(content, context)
    old = _old_values(content, reference_file.type_file)

    assert result.ok, [str(issue) for issue in result.errors[:10]]
    per_row = len(MONETARY_COLUMNS[reference_file.type_file])
    assert len(result.items) * per_row == len(result.monetary_values) == len(old)

    descriptions = [item.description for item in result.items for _ in range(per_row)]
    differences = []
    for (code, description, unit, classification, value), money, new_description in zip(
        old, result.monetary_values, descriptions
    ):
        new = (money.code, new_description, money.unit, money.classification)
        same_value = money.value == Decimal(repr(value)) and float(money.value) == value
        if new != (code, description, unit, classification) or not same_value:
            differences.append(
                f"linha {money.origin.row}: antigo={(code, description, unit, classification, value)!r} "
                f"novo={new + (money.value,)!r}"
            )
    assert not differences, "\n".join(differences[:10])


def test_there_is_a_file_for_each_parsed_type():
    assert {f.type_file for _, f in FILES} == PARSED_TYPES


def test_sicro_parsers_are_registered_by_the_app():
    assert isinstance(registry.get("SC", "SI"), SicroCompositionsParser)
    assert isinstance(registry.get("SC", "MA"), SicroMaterialsParser)
    assert isinstance(registry.get("SC", "MO"), SicroWorkmenParser)
    assert isinstance(registry.get("SC", "EQ"), SicroEquipmentParser)
    assert {("SC", t) for t in PARSED_TYPES} <= set(registry.available())


def test_context_defaults():
    context = ParseContext("SC", "SI", "DF", "ON", date(2023, 7, 1))
    assert context.reader == "calamine" and context.sheet_name is None
