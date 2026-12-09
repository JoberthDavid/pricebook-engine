"""
Parser do sintético de composições (SI).

Planilhas geradas no teste cobrem os casos de borda; a planilha real de
DF 07/2023 confere contagens e alguns registros conhecidos. A
equivalência linha a linha com o caminho antigo fica em
ingestion/tests/test_parser_equivalence.py, que precisa do Django.
"""

import io
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from parsers.base import ParseContext, Parser, ReadError
from parsers_sicro import all_parsers
from parsers_sicro.synthetic import (
    SicroCompositionsParser,
    is_numeric,
    is_numeric_or_dash,
    is_text,
    matches_pattern,
)
from structures.records import SourceRef

REAL_SI = Path(__file__).resolve().parents[2] / "ingestion" / "tests" / "reference_cases" / "df-2023-07" / "SI.xlsx"

HEADER = [
    ["CGCIT", "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO", None, "DNIT"],
    ["Relatório Sintético de Composições de Custos", None, None, None],
    ["Distrito Federal - Julho/2023", None, None, None],
    ["Código", "Descrição do Serviço", "Unidade", "Custo Unitário"],
]


def xlsx(rows, sheet="Sheet1") -> bytes:
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = sheet
    for row in rows:
        worksheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def parse(rows, reader="calamine", **context):
    content = xlsx(rows)
    ctx = ParseContext("SC", "SI", "DF", "ON", date(2023, 7, 1), reader=reader, **context)
    return SicroCompositionsParser().parse(content, ctx)


READERS = ["calamine", "openpyxl"]


def setup_module():
    pytest.importorskip("python_calamine")


# ----------------------------------------------------------------------
# Contrato
# ----------------------------------------------------------------------


def test_contract_and_registration_list():
    parser = SicroCompositionsParser()
    assert isinstance(parser, Parser)
    assert (parser.methodology, parser.type_file) == ("SC", "SI")
    assert [p.type_file for p in all_parsers()] == ["SI", "MA", "MO", "EQ", "AN"]


# ----------------------------------------------------------------------
# Leitura
# ----------------------------------------------------------------------


@pytest.mark.parametrize("reader", READERS)
def test_reads_rows_after_header(reader):
    result = parse(
        HEADER
        + [
            ["0307731", " Aparelho de apoio\xa0", "dm³", 116.68],
            ["4011209", "Base de solo", " m³ ", "1.234,56"],
            ["5914655", "Transporte", "tkm", "-"],
        ],
        reader=reader,
    )

    assert result.ok and result.issues == ()
    assert result.methodology == "SC" and result.type_file == "SI"
    assert [(i.code, i.description, i.unit) for i in result.items] == [
        ("0307731", "Aparelho de apoio", "dm³"),
        ("4011209", "Base de solo", "m³"),
        ("5914655", "Transporte", "tkm"),
    ]
    assert [m.value for m in result.monetary_values] == [Decimal("116.68"), Decimal("1234.56"), Decimal(0)]
    assert {(m.group, m.classification) for m in result.monetary_values} == {("CO", "PC")}
    assert result.items[0].origin == SourceRef("Sheet1", 5)
    assert result.monetary_values[2].origin == SourceRef("Sheet1", 7)


def test_values_are_decimal_without_binary_error():
    result = parse(HEADER + [["0307731", "Item", "un", 0.1], ["0307732", "Item", "un", 7]])
    assert [m.value for m in result.monetary_values] == [Decimal("0.1"), Decimal(7)]
    assert all(isinstance(m.value, Decimal) for m in result.monetary_values)


def test_header_lines_that_look_like_data_are_skipped_until_first_valid_row():
    # "-" no valor não abre os dados no SI (o detector exige número),
    # mas depois de abertos o "-" vale zero, como no caminho antigo.
    result = parse(
        HEADER
        + [
            ["0000001", "Linha de título", "un", "-"],
            ["0307731", "Primeira", "un", 1],
            ["0307732", "Segunda", "un", "-"],
        ]
    )
    assert [i.code for i in result.items] == ["0307731", "0307732"]


def test_numeric_code_keeps_text_form():
    result = parse(HEADER + [[4011209, "Base", "m³", 10]])
    assert result.items[0].code == "4011209"


# ----------------------------------------------------------------------
# Problemas: o arquivo inteiro é examinado
# ----------------------------------------------------------------------


def test_invalid_rows_become_issues_and_are_not_recorded():
    result = parse(
        HEADER
        + [
            ["0307731", "Válida", "un", 1],
            ["ABC", "Código inválido", "un", 2],
            ["0307733", None, "un", 3],
            ["0307734", "Sem unidade", None, 4],
            ["0307735", "Valor inválido", "un", "R$ 5"],
            [],
            ["0307736", "Válida depois dos erros", "un", 6],
            ["Fonte: DNIT", None, None, None],
        ]
    )

    assert not result.ok
    assert [i.code for i in result.items] == ["0307731", "0307736"]
    assert len(result.monetary_values) == 2
    problems = [(e.origin.row, e.column) for e in result.errors]
    assert problems == [
        (6, "código"),
        (7, "descrição"),
        (8, "unidade"),
        (9, "custo unitário"),
        (10, None),  # linha vazia no meio dos dados
        (12, "código"),
    ]
    assert "linha vazia" in result.errors[4].message


def test_file_without_data_rows():
    result = parse(HEADER)
    assert not result.ok
    (error,) = result.errors
    assert "nenhuma linha de dados de composição" in error.message
    assert error.origin == SourceRef("Sheet1", 1)


def test_duplicate_codes_are_warnings():
    result = parse(
        HEADER
        + [
            ["0307731", "Item", "un", 1],
            ["0307731", "Item", "un", 1],
            ["0307731", "Outro", "un", 1],
        ]
    )
    assert result.ok
    assert len(result.items) == 3, "as linhas repetidas seguem para a ingestão, como hoje"
    messages = [w.message for w in result.warnings]
    assert "linha idêntica; primeira ocorrência na linha 5" in messages[0]
    assert "descrição ou unidade diferente" in messages[1]


def test_sheet_selection_and_read_errors():
    content = xlsx(HEADER + [["0307731", "Item", "un", 1]], sheet="Composições")
    parser = SicroCompositionsParser()

    result = parser.parse(content, ParseContext("SC", "SI", "DF", "ON", date(2023, 7, 1), sheet_name="Composições"))
    assert result.items[0].origin.sheet == "Composições"

    with pytest.raises(ReadError):
        parser.parse(b"nao e xlsx", ParseContext("SC", "SI", "DF", "ON", date(2023, 7, 1)))


# ----------------------------------------------------------------------
# Predicados copiados do caminho antigo
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "value, text_, numeric, numeric_or_dash",
    [
        (None, False, False, False),
        ("", False, False, False),
        ("  ", False, False, False),
        ("abc", True, False, False),
        ("-", True, False, True),
        (" - ", True, False, True),
        ("12.5", True, True, True),
        (" 7 ", True, True, True),
        (3, True, True, True),
        (2.5, True, True, True),
        ("1.234,56", True, False, False),  # o detector antigo não aceita vírgula
    ],
)
def test_cell_predicates(value, text_, numeric, numeric_or_dash):
    assert is_text(value) is text_
    assert is_numeric(value) is numeric
    assert is_numeric_or_dash(value) is numeric_or_dash


def test_matches_pattern():
    assert matches_pattern(" 0307731 ", r"\d{7}")
    assert matches_pattern(4011209, r"\d{7}")
    assert not matches_pattern("030773", r"\d{7}")
    assert not matches_pattern(None, r"\d{7}")


# ----------------------------------------------------------------------
# Planilha real
# ----------------------------------------------------------------------


@pytest.mark.parametrize("reader", READERS)
def test_real_file_df_2023_07(reader):
    content = REAL_SI.read_bytes()
    result = SicroCompositionsParser().parse(
        content, ParseContext("SC", "SI", "DF", "ON", date(2023, 7, 1), reader=reader)
    )

    assert result.ok and result.issues == ()
    assert len(result.items) == len(result.monetary_values) == 6370
    assert len({i.code for i in result.items}) == 6370

    first = result.items[0]
    assert (first.code, first.unit, first.origin.row) == ("0307731", "dm³", 4)
    assert result.monetary_values[0].value == Decimal("116.68")
    assert result.items[-1].origin.row == 6373
    assert result.monetary_values[-1].value == Decimal("54.55")
