"""
Parsers dos sintéticos de materiais (MA), mão de obra (MO) e equipamentos
(EQ). O SI tem o seu próprio arquivo; a lógica comum (detecção,
linhas inválidas, duplicidade) está coberta lá.
"""

import io
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from parsers.base import ParseContext
from parsers_sicro.synthetic import SicroEquipmentParser, SicroMaterialsParser, SicroWorkmenParser

pytest.importorskip("python_calamine")

CASE = Path(__file__).resolve().parents[2] / "ingestion" / "tests" / "reference_cases" / "df-2023-07"


def xlsx(rows) -> bytes:
    workbook = openpyxl.Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def parse(parser, rows, type_file):
    return parser.parse(xlsx(rows), ParseContext("SC", type_file, "DF", "ON", date(2023, 7, 1)))


def summary(result):
    return [(m.code, m.unit, m.value, m.group, m.classification) for m in result.monetary_values]


# ----------------------------------------------------------------------
# MA
# ----------------------------------------------------------------------


def test_materials():
    result = parse(
        SicroMaterialsParser(),
        [
            ["CGCIT", "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO", None, "DNIT"],
            ["Código", "Descrição", "Unidade", "Preço Unitário (R$)"],
            ["M0003", "Aço CA 25", "kg", 7.688],
            ["M0004", "Aço CA 50", "kg", "-"],
        ],
        "MA",
    )
    assert result.ok and result.type_file == "MA"
    assert summary(result) == [
        ("M0003", "kg", Decimal("7.688"), "MA", "CT"),
        ("M0004", "kg", Decimal(0), "MA", "CT"),
    ]
    assert [i.description for i in result.items] == ["Aço CA 25", "Aço CA 50"]


def test_materials_first_row_may_have_dash():
    # No MA o detector aceita "-" (is_numeric_or_dash), diferente do SI.
    result = parse(SicroMaterialsParser(), [["M0001", "Item", "un", "-"]], "MA")
    assert summary(result) == [("M0001", "un", Decimal(0), "MA", "CT")]


# ----------------------------------------------------------------------
# MO
# ----------------------------------------------------------------------

MO_HEADER = ["Código", "Descrição", "Unidade", "Salário (R$)", "Encargos Totais", "Custo (R$)", "Periculosidade"]


def test_workmen_record_the_cost_column():
    result = parse(
        SicroWorkmenParser(),
        [MO_HEADER, ["P9801", "Ajudante", "h", 6.63, 2.010987, 19.9628, 0]],
        "MO",
    )
    assert result.ok
    assert summary(result) == [("P9801", "h", Decimal("19.9628"), "MO", "CT")]


def test_workmen_validate_every_numeric_column():
    result = parse(
        SicroWorkmenParser(),
        [MO_HEADER, ["P9801", "Ajudante", "h", 6.63, 2.0, 19.9, 0], ["P9802", "Outro", "h", "x", 2.0, 19.9, 0]],
        "MO",
    )
    (error,) = result.errors
    assert (error.origin.row, error.column) == (3, "salário")
    assert [i.code for i in result.items] == ["P9801"]


# ----------------------------------------------------------------------
# EQ
# ----------------------------------------------------------------------


def eq_row(code, productive, unproductive, middle=(1, 2, 3, 4, 5, 6, 7)):
    return [code, f"Equipamento {code}", *middle, productive, unproductive]


def test_equipment_two_values_and_fixed_unit():
    result = parse(SicroEquipmentParser(), [eq_row("E9001", 19.889, 12.3605), eq_row("A9335", "-", 85.7879)], "EQ")
    assert result.ok
    assert summary(result) == [
        ("E9001", "h", Decimal("19.889"), "EQ", "PR"),
        ("E9001", "h", Decimal("12.3605"), "EQ", "IM"),
        ("A9335", "h", Decimal(0), "EQ", "PR"),
        ("A9335", "h", Decimal("85.7879"), "EQ", "IM"),
    ]
    assert {i.unit for i in result.items} == {"h"}


def test_equipment_empty_middle_columns_are_accepted_after_the_first_row():
    # Como no caminho antigo (NaN não usado): 49 equipamentos de DF 07/2023
    # têm essas colunas vazias. Na primeira linha o detector exige todas.
    empty = (None,) * 7
    result = parse(SicroEquipmentParser(), [eq_row("E9001", 1, 2), eq_row("E9013", 426.1716, 100.8342, empty)], "EQ")
    assert result.ok
    assert [i.code for i in result.items] == ["E9001", "E9013"]

    only_empty = parse(SicroEquipmentParser(), [eq_row("E9013", 1, 2, empty)], "EQ")
    assert not only_empty.ok and "nenhuma linha de dados de equipamento" in only_empty.errors[0].message


def test_equipment_recorded_values_cannot_be_empty():
    result = parse(SicroEquipmentParser(), [eq_row("E9001", 1, 2), eq_row("E9002", None, 2)], "EQ")
    (error,) = result.errors
    assert (error.origin.row, error.column) == (2, "custo produtivo")


# ----------------------------------------------------------------------
# Planilhas reais de DF 07/2023
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "parser, file_name, items, values, warnings",
    [
        (SicroMaterialsParser(), "MA.xlsx", 1657, 1657, 0),
        (SicroWorkmenParser(), "MO-ON.xlsx", 113, 113, 0),
        (SicroWorkmenParser(), "MO-DS.xlsx", 113, 113, 0),
        # 530 linhas, 508 códigos: 22 linhas repetidas viram aviso
        (SicroEquipmentParser(), "EQ-ON.xlsx", 530, 1060, 22),
        (SicroEquipmentParser(), "EQ-DS.xlsx", 530, 1060, 22),
    ],
    ids=lambda x: x if isinstance(x, str) else None,
)
def test_real_files(parser, file_name, items, values, warnings):
    result = parser.parse((CASE / file_name).read_bytes(), ParseContext("SC", str(parser.type_file), "DF", "ON", date(2023, 7, 1)))

    assert result.ok
    assert (len(result.items), len(result.monetary_values), len(result.warnings)) == (items, values, warnings)
    assert all(isinstance(m.value, Decimal) for m in result.monetary_values)


def test_real_workmen_first_row():
    result = SicroWorkmenParser().parse((CASE / "MO-ON.xlsx").read_bytes(), ParseContext("SC", "MO", "DF", "ON", date(2023, 7, 1)))
    first = result.items[0]
    assert (first.code, first.description, first.unit, first.origin.row) == ("P9801", "Ajudante", "h", 6)
    assert result.monetary_values[0].value == Decimal("19.9628")
