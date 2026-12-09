"""
Equivalência entre os parsers novos e a preparação antiga (pandas), linha
a linha, nas planilhas dos casos de referência.

Enquanto a fase 5 não liga os parsers à gravação, este é o teste que
garante que eles leem o mesmo que o caminho antigo. A fase 4 acrescenta
MA, MO e EQ à lista PARSED_TYPES.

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
from parsers_sicro.synthetic import SicroCompositionsParser

pytest.importorskip("python_calamine")

PARSED_TYPES = {"SI"}

FILES = [
    (case, reference_file)
    for case in discover_cases()
    for reference_file in case.files
    if reference_file.type_file in PARSED_TYPES and case.locate(reference_file) is not None
]


def _old_rows(content: bytes, type_file: str) -> list[tuple]:
    data_frame = prepare_synthetic_dataframe(content, type_file).data_frame
    return [
        (row.code, row.description, row.unit, float(row.monetary_value))
        for row in data_frame.itertuples(index=False)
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
    old = _old_rows(content, reference_file.type_file)

    assert result.ok, [str(issue) for issue in result.errors[:10]]
    assert len(result.items) == len(result.monetary_values) == len(old)

    differences = []
    for (code, description, unit, value), item, money in zip(old, result.items, result.monetary_values):
        new = (item.code, item.description, item.unit)
        same_value = money.value == Decimal(repr(value)) and float(money.value) == value
        if new != (code, description, unit) or not same_value or money.code != item.code:
            differences.append(f"linha {item.origin.row}: antigo={(code, description, unit, value)!r} novo={new + (money.value,)!r}")
    assert not differences, "\n".join(differences[:10])


def test_there_is_a_file_for_each_parsed_type():
    assert {f.type_file for _, f in FILES} == PARSED_TYPES


def test_sicro_parsers_are_registered_by_the_app():
    assert isinstance(registry.get("SC", "SI"), SicroCompositionsParser)
    assert ("SC", "SI") in registry.available()


def test_context_defaults():
    context = ParseContext("SC", "SI", "DF", "ON", date(2023, 7, 1))
    assert context.reader == "calamine" and context.sheet_name is None
