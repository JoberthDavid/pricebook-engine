"""
Parser do analítico (AN). A equivalência com o caminho antigo em todo o
arquivo real fica em ingestion/tests/test_parser_equivalence.py; aqui,
blocos gerados cobrem cada regra e os casos de borda, inclusive os
blocos malformados da D4.
"""

import io
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from parsers.base import ParseContext
from parsers_sicro.analytic import SicroAnalyticParser
from structures.records import SourceRef

pytest.importorskip("python_calamine")

REAL_AN = Path(__file__).resolve().parents[2] / "ingestion" / "tests" / "reference_cases" / "df-2023-07" / "AN.xlsx"

N = None
BANNER = "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO"
UNIT_COST = "Custo Unitário de Referência"
VALUES = "Valores em reais (R$)"


def head(code, description="Composição", production=2, unit="m³", fic=None):
    return [
        ["CGCIT", N, N, N, N, N, N, N, "DNIT"],
        [BANNER, N, N, "Distrito Federal", N, N, N, fic],
        [UNIT_COST, N, N, "Julho/2023", N, N, "Produção da equipe ", production, unit],
        [code, description, N, N, N, N, N, VALUES],
    ]


def xlsx(rows) -> bytes:
    workbook = openpyxl.Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def parse(rows, reader="calamine"):
    return SicroAnalyticParser().parse(xlsx(rows), ParseContext("SC", "AN", "DF", "ON", date(2023, 7, 1), reader=reader))


def inputs(result, index=0):
    return [(i.kind, i.code, i.quantity, i.unit, i.use, i.proprietary_code) for i in result.compositions[index].inputs]


@pytest.mark.parametrize("reader", ["calamine", "openpyxl"])
def test_block_with_every_kind_of_input(reader):
    rows = head("0307731", production=2, unit="dm³") + [
        ["A - EQUIPAMENTOS", N, "Quantidade", "Utilização"],
        ["E9571", "Betoneira", 1, 0.5, 0.5, 1.2, 0.4, N, 1.0],
        ["B - MÃO DE OBRA", N, "Quantidade", "Unidade"],
        ["P9821", "Pedreiro", 2, "h", N, 27.5638, N, N, 55.1276],
        ["C - MATERIAL", N, "Quantidade", "Unidade"],
        ["M0798", "Apoio de neoprene", 1, "dm³", N, 86.9343, N, N, 86.9343],
        ["D - ATIVIDADES AUXILIARES"],
        ["1107892", "Concreto", 0.25, "m³", N, 400, N, N, 100],
        ["E - TEMPO FIXO", N, "Código", "Quantidade", "Unidade"],
        ["M0798", "Apoio de neoprene - Caminhão", "5914655", 0.0032, "t", N, 32.08, N, 0.1027],
        ["F - MOMENTO DE TRANSPORTE"],
        ["M0798", "Apoio de neoprene - Caminhão", 0.0032, "tkm", "5914449", "5914464", "5914479"],
        ["M0798", "Apoio de neoprene - Trem", 0.5, "tkm", N, N, N, "5915000"],
    ]
    result = parse(rows, reader)

    assert result.ok, result.issues
    (composition,) = result.compositions
    assert (composition.code, composition.unit, composition.production, composition.fic, composition.group) == (
        "0307731",
        "dm³",
        Decimal(2),
        Decimal(0),  # título sem FIC: vazio vale 0, como o fillna antigo
        "03",
    )
    assert composition.origin == SourceRef("Sheet", 4)
    assert inputs(result) == [
        ("EQ", "E9571", Decimal(1), "h", Decimal("0.5"), None),
        ("MO", "P9821", Decimal(2), "h", None, None),
        ("MA", "M0798", Decimal(1), "dm³", None, None),
        ("AX", "1107892", Decimal("0.25"), "m³", None, None),
        ("TF", "5914655", Decimal("0.0032"), "t", None, "M0798"),
        ("LN", "5914449", Decimal("0.0032"), "tkm", None, "M0798"),
        ("RP", "5914464", Decimal("0.0032"), "tkm", None, "M0798"),
        ("PV", "5914479", Decimal("0.0032"), "tkm", None, "M0798"),
        ("FO", "5915000", Decimal("0.5"), "tkm", None, "M0798"),
    ]
    assert composition.inputs[2].description == "Apoio de neoprene"
    assert composition.inputs[2].origin == SourceRef("Sheet", 10)


def test_fic_and_production_belong_to_their_own_block():
    result = parse(
        head("1000001", production=2, fic=0.01)
        + [["P9821", "Pedreiro", 1, "h"]]
        + head("1000002", production=8, unit="t", fic=0.02)
        + [["P9821", "Pedreiro", 3, "h"]]
    )
    assert result.ok
    assert [(c.code, c.production, c.unit, c.fic) for c in result.compositions] == [
        ("1000001", Decimal(2), "m³", Decimal("0.01")),
        ("1000002", Decimal(8), "t", Decimal("0.02")),
    ]
    assert [c.inputs[0].quantity for c in result.compositions] == [Decimal(1), Decimal(3)]


def test_first_row_is_skipped_like_the_old_header():
    # A primeira linha não vazia era o cabeçalho do read_excel antigo.
    # Aqui a planilha começa direto na linha de título, que é descartada.
    result = parse(head("1000001")[1:])
    assert not result.ok and "0 linha(s)" in result.errors[0].message


# ----------------------------------------------------------------------
# D4: blocos malformados
# ----------------------------------------------------------------------


def test_block_without_banner_is_an_error():
    rows = head("1000001") + head("1000002")[2:]  # o segundo bloco não tem a linha de título
    result = parse(rows)
    assert not result.ok
    (error,) = result.errors
    assert "composição 1000002" in error.message and "0 linha(s)" in error.message
    assert [c.code for c in result.compositions] == ["1000001"]


def test_block_with_two_unit_cost_rows_is_an_error():
    extra = [UNIT_COST, N, N, "Julho/2023", N, N, "Produção da equipe ", 9, "m³"]
    rows = head("1000001")[:3] + [extra] + head("1000001")[3:]
    result = parse(rows)
    assert not result.ok and "2 linha(s) 'Custo Unitário de Referência'" in result.errors[0].message


def test_trailing_title_without_code_is_a_warning():
    result = parse(head("1000001") + [["P9821", "Pedreiro", 1, "h"]] + head("1000002")[:3])
    assert result.ok and len(result.compositions) == 1
    assert "fim do arquivo" in result.warnings[0].message


# ----------------------------------------------------------------------
# Outros problemas
# ----------------------------------------------------------------------


def test_input_before_first_composition():
    rows = [["CGCIT"], ["P9821", "Pedreiro", 1, "h"], ["P9822", "Servente", 1, "h"]] + head("1000001")[1:]
    result = parse(rows)
    assert not result.ok
    assert [e.message for e in result.errors] == ["insumo antes da primeira composição"]


def test_invalid_values_point_to_the_row():
    result = parse(head("1000001", production="x") + [["P9821", "Pedreiro", "muito", "h"], ["P9822", "Servente", 1, N]])
    problems = [(e.origin.row, e.column) for e in result.errors]
    assert (3, "produção") in problems
    assert (5, "quantidade") in problems
    # sem unidade, a linha de mão de obra não é reconhecida como insumo (como no caminho antigo, a
    # regra só olha o código); a unidade vazia é erro
    assert (6, "unidade") in problems


def test_invalid_composition_code():
    result = parse(head("ABC1234"))
    assert not result.ok and "código de composição inválido" in result.errors[0].message


def test_duplicate_composition_is_a_warning():
    result = parse(head("1000001") + head("1000001"))
    assert result.ok and len(result.compositions) == 2
    assert result.warnings[0].message == "composição 1000001 aparece 2 vezes no arquivo"


def test_empty_file():
    result = parse([["CGCIT"], ["texto"]])
    assert not result.ok and "nenhuma composição" in result.errors[0].message


# ----------------------------------------------------------------------
# Planilha real
# ----------------------------------------------------------------------


def test_real_file_df_2023_07():
    result = SicroAnalyticParser().parse(REAL_AN.read_bytes(), ParseContext("SC", "AN", "DF", "ON", date(2023, 7, 1)))

    assert result.ok and result.issues == ()
    assert len(result.compositions) == 6370
    kinds = {}
    for composition in result.compositions:
        for record in composition.inputs:
            kinds[record.kind] = kinds.get(record.kind, 0) + 1
    # As mesmas contagens da referência gravada pelo caminho antigo.
    assert kinds == {"AX": 10850, "EQ": 9816, "MA": 9323, "MO": 6180, "TF": 6331, "LN": 5924, "RP": 5924, "PV": 5924, "FO": 856}
    first = result.compositions[0]
    assert (first.code, first.unit, first.production, first.fic) == ("0307731", "dm³", Decimal(2), Decimal(0))
