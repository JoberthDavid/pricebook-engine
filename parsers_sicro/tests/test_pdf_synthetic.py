"""
Sintéticos do SICRO em PDF. Os arquivos reais de DF 01/2017 conferem
contagens, linhas com descrição quebrada e colunas; PDFs gerados no teste
(parsers.testing.pdf) cobrem os casos de borda.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from parsers.base import ParseContext
from parsers_sicro.identify import identify
from parsers_sicro.pdf_synthetic import (
    SicroCompositionsPdfParser,
    SicroEquipmentPdfParser,
    SicroMaterialsPdfParser,
    SicroWorkmenPdfParser,
)
from parsers.testing import pdf

pytest.importorskip("pdfplumber")

CASE = Path(__file__).resolve().parents[2] / "ingestion" / "tests" / "reference_cases" / "df-2017-01"
CONTEXT = ParseContext("SC", "SI", "DF", "ON", date(2017, 1, 1))


def parse(parser, file_name):
    return parser.parse((CASE / file_name).read_bytes(), CONTEXT)


def by_code(result):
    return {item.code: item for item in result.items}


def values(result, code):
    return [(m.value, m.group, m.classification, m.unit) for m in result.monetary_values if m.code == code]


# ----------------------------------------------------------------------
# Arquivos reais
# ----------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize(
    "parser, file_name, items, monetary_values",
    [
        (SicroCompositionsPdfParser(), "SI.pdf", 6060, 6060),
        (SicroMaterialsPdfParser(), "MA.pdf", 1521, 1521),
        (SicroWorkmenPdfParser(), "MO.pdf", 98, 98),
        (SicroEquipmentPdfParser(), "EQ.pdf", 364, 728),
    ],
    ids=["SI", "MA", "MO", "EQ"],
)
def test_real_files_counts(parser, file_name, items, monetary_values):
    result = parse(parser, file_name)
    assert result.ok and result.issues == ()
    assert (len(result.items), len(result.monetary_values)) == (items, monetary_values)
    assert all(isinstance(m.value, Decimal) for m in result.monetary_values)


@pytest.mark.slow
def test_compositions_known_rows():
    result = parse(SicroCompositionsPdfParser(), "SI.pdf")
    items = by_code(result)
    first = result.items[0]
    assert (first.code, first.unit, first.origin.sheet, first.origin.row) == ("0307731", "dm³", "página 1", 6)
    assert values(result, "0308308") == [(Decimal("15212.43"), "CO", "PC", "un")]
    # Descrição em duas linhas: a continuação é juntada com espaço.
    assert items["1917439"].description.endswith("distância de recalque de 5.900 a 6.100 m")
    assert "  " not in items["1917439"].description


@pytest.mark.slow
def test_materials_and_workmen():
    materials = parse(SicroMaterialsPdfParser(), "MA.pdf")
    assert values(materials, "M0003") == [(Decimal("2.8793"), "MA", "CT", "kg")]
    assert by_code(materials)["M0003"].description == "Aço CA 25"

    workmen = parse(SicroWorkmenPdfParser(), "MO.pdf")
    # Custo (R$), última coluna; salário e encargos (em %) não são gravados.
    assert values(workmen, "P9801") == [(Decimal("15.5221"), "MO", "CT", "h")]
    assert values(workmen, "P9804") == [(Decimal("3503.4523"), "MO", "CT", "mês")]


def test_equipment_two_values_and_wrapped_description():
    result = parse(SicroEquipmentPdfParser(), "EQ.pdf")
    assert values(result, "E9001") == [
        (Decimal("14.7812"), "EQ", "PR", "h"),
        (Decimal("9.1681"), "EQ", "IM", "h"),
    ]
    assert by_code(result)["E9001"].description == (
        "Conjunto vibratório para tubos de concreto com encaixe PB e 3 jogos de formas - D = 60 cm - 2,2 kW"
    )


@pytest.mark.parametrize(
    "file_name, type_file, type_system",
    [("SI.pdf", "SI", "ON"), ("MA.pdf", "MA", "NA"), ("MO.pdf", "MO", "ON"), ("EQ.pdf", "EQ", "ON")],
)
def test_identification(file_name, type_file, type_system):
    found = identify((CASE / file_name).read_bytes())
    assert (found.type_file, found.type_system, found.uf, found.data_base) == (type_file, type_system, "DF", date(2017, 1, 1))
    assert found.report.endswith("(PDF)")


# ----------------------------------------------------------------------
# PDFs gerados
# ----------------------------------------------------------------------

HEADER = [(25, 30, "DNIT"), (135, 30, "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO"), (223, 47, "Goiás - Março/2016")]
MO_HEADER = HEADER + [(28, 65, "Código"), (163, 65, "Descrição"), (320, 65, "Unidade"), (513, 65, "Custo (R$)")]


def mo_row(top, code, description, unit, salary, charges, cost):
    return [(31, top, code), (59, top, description), (334, top, unit), (400, top, salary), (441, top, charges), (543, top, cost)]


def test_generated_workmen_with_continuation_page_number_and_two_pages():
    content = pdf(
        [
            MO_HEADER
            + mo_row(80, "P9801", "Ajudante", "h", "5,9662", "160,1683%", "15,5221")
            + mo_row(89, "P9802", "Ajudante", "h", "7,1594", "159,7774%", "1.234,5")
            + [(59, 98, "especializado")]
            + [(295, 812, "1")],
            MO_HEADER + mo_row(80, "P9803", "Almoxarife", "mês", "-", "100%", "-"),
        ]
    )
    result = SicroWorkmenPdfParser().parse(content, CONTEXT)

    assert result.ok, result.issues
    assert [(i.code, i.description, i.unit) for i in result.items] == [
        ("P9801", "Ajudante", "h"),
        ("P9802", "Ajudante especializado", "h"),
        ("P9803", "Almoxarife", "mês"),
    ]
    assert [m.value for m in result.monetary_values] == [Decimal("15.5221"), Decimal("1234.5"), Decimal(0)]
    assert result.items[2].origin.sheet == "página 2"
    assert identify(content).type_file == "MO" and identify(content).uf == "GO"


def test_generated_errors():
    content = pdf(
        [
            MO_HEADER
            + mo_row(80, "P9801", "Ajudante", "h", "5,9662", "160,1683", "15,5221")  # encargos sem %
            + mo_row(89, "P9802", "Ajudante", "h", "7,1594", "159%", "R$ 1")
            + [(31, 98, "P9803"), (59, 98, "Sem valores")]
        ]
    )
    result = SicroWorkmenPdfParser().parse(content, CONTEXT)

    assert not result.ok and result.items == ()
    by_row = {}
    for error in result.errors:
        by_row.setdefault(error.origin.row, []).append(error.message)
    assert by_row[4] == ["encargos totais: esperado percentual, veio '160,1683'"]
    # "R$ 1" são duas palavras: as colunas da linha se deslocam e ela é recusada.
    assert len(by_row[5]) >= 1
    assert "colunas faltando" in by_row[6][0]


def test_generated_without_data():
    result = SicroCompositionsPdfParser().parse(pdf([HEADER]), CONTEXT)
    assert not result.ok and "nenhuma linha de dados de composição" in result.errors[0].message
