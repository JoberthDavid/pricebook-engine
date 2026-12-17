"""
Leitor dos índices de reajustamento: os 29 PDFs de obras rodoviárias do
DNIT (1994 a out/2026) e PDFs gerados para os casos de borda.
"""

from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from parsers.testing import pdf
from parsers_indices.names import normalize_label
from parsers_indices.reader import month_column, parse_number, read

pytest.importorskip("pdfplumber")

DATA = Path(__file__).parent / "data" / "rodoviario"
EXPECTED = {
    "1994-1996": 135, "1997-1999": 180, "2000": 55, "2001": 130, "2002": 120, "2003": 120, "2004": 120,
    "2005": 149, "2006": 174, "2007": 180, "2008": 180, "2009": 216, "2010": 228, "2011": 228, "2012": 228,
    "2013": 228, "2014": 228, "2015": 228, "2016": 228, "2017": 264, "2018": 264, "2019": 312, "2020": 312,
    "2021": 317, "2022": 324, "2023": 336, "2024": 276, "2025": 275, "2026-10": 220,
}  # fmt: skip


def load(name):
    return read((DATA / f"{name}.pdf").read_bytes())


def series(result, key, base):
    return {v.month: v.value for v in result.values if v.key == key and v.base == base}


@pytest.mark.parametrize("name, count", sorted(EXPECTED.items()))
def test_real_files_read_without_errors(name, count):
    result = load(name)
    assert result.errors == ()
    assert len(result.values) == count
    assert len({(v.key, v.base, v.month) for v in result.values}) == count  # nenhum mês repetido


def test_first_and_latest_values():
    old = load("1994-1996")
    terraplanagem = series(old, "TERRAPLANAGEM", date(1994, 8, 1))
    assert terraplanagem[date(1994, 8, 1)] == Decimal("100.000")
    assert terraplanagem[date(1996, 12, 1)] == Decimal("124.595")

    latest = load("2026-10")
    cap = series(latest, "CIMENTO ASFALTICO PETROLEO CAP", date(2000, 12, 1))
    assert cap[date(2026, 4, 1)] == Decimal("1075.242")  # com separador de milhar
    assert max(cap) == date(2026, 10, 1) and len(cap) == 10


def test_july_1995_and_1996_are_missing_not_shifted():
    igp = series(load("1994-1996"), "IGP DI", date(1994, 8, 1))
    assert date(1995, 7, 1) not in igp and date(1996, 7, 1) not in igp
    assert igp[date(1995, 6, 1)] == Decimal("118.090")
    assert igp[date(1995, 8, 1)] == Decimal("122.300")


def test_numbers_on_the_line_below_the_name():
    result = load("2001")
    assert series(result, "TERRAPLANAGEM", date(2000, 12, 1))[date(2000, 12, 1)] == Decimal("100.000")
    assert series(result, "IGP DI", date(1994, 8, 1))[date(2001, 12, 1)] == Decimal("214.137")


def test_dot_decimal_in_september_2003():
    result = load("2003")
    assert series(result, "TERRAPLANAGEM", date(2000, 12, 1))[date(2003, 9, 1)] == Decimal("144.800")
    assert len(result.warnings) == 10 and "ponto decimal" in result.warnings[0].message


def test_discontinued_series_footnote():
    result = load("2025")
    adp = series(result, "ASFALTO DILUIDO DE PETROLEO ADP", date(2000, 12, 1))
    assert max(adp) == date(2025, 11, 1)  # "ADP1": a chamada de rodapé sai do nome
    (note,) = result.warnings
    assert "descontinuado" in note.message and note.subject == "ASFALTO DILUIDO DE PETROLEO ADP"


@pytest.mark.slow
def test_all_files_label_combinations():
    """57 grafias (sem a chamada de rodapé de "ADP1"); normalizadas, 50 combinações de nome e base, em 33 séries."""
    raw, keys = set(), Counter()
    for name in EXPECTED:
        for value in load(name).values:
            raw.add((value.label.upper(), value.base))
            keys[(value.key, value.base)] += 1
    assert (len(raw), len(keys), sum(keys.values())) == (57, 50, 6255)


def test_helpers():
    assert month_column("jan/05") == date(2005, 1, 1)
    assert month_column("12/26") == date(2026, 12, 1)
    assert month_column("ago/94") == date(1994, 8, 1)
    assert month_column("13/26") is None
    assert parse_number("1.052,513") == (Decimal("1052.513"), False)
    assert parse_number("144.800") == (Decimal("144.800"), True)
    assert parse_number("-0,165") == (Decimal("-0.165"), False)
    assert parse_number("abc") is None
    assert normalize_label("Índice de Emulsão Asfáltica Modificada") == "EMULSAO ASFALTICA MODIFICADA"
    assert normalize_label("CONSULTORIA ( Supervisão e Projetos)") == "CONSULTORIA SUPERVISAO E PROJETOS"


# ----------------------------------------------------------------------
# PDFs gerados
# ----------------------------------------------------------------------

MONTH_X = [260, 300, 340, 380]
HEADER = [(30, 100, "Descrição dos índices")] + [(x, 100, f"{m:02}/24") for x, m in zip(MONTH_X, (1, 2, 3, 4))] + [
    (440, 96, "Variação no"), (448, 104, "mês"),
]  # fmt: skip


def row(top, label, values, variation=None):
    words = [(30, top, label), (200, top, "dez/2000 = 100")]
    words += [(x, top, v) for x, v in zip(MONTH_X, values) if v]
    if variation:
        words.append((440, top, variation))
    return words


def test_generated_missing_month_stays_empty():
    content = pdf([HEADER + row(120, "Drenagem", ["100,000", "", "102,000", "103,020"], "1,000")])
    result = read(content)

    assert result.ok, result.issues
    assert {v.month.month: v.value for v in result.values} == {1: Decimal("100"), 3: Decimal("102"), 4: Decimal("103.020")}


def test_generated_variation_mismatch_is_an_error():
    content = pdf([HEADER + row(120, "Drenagem", ["100,000", "101,000", "102,000", "103,020"], "2,500")])
    result = read(content)

    assert not result.ok
    assert "variação no mês impressa 2.500% não confere com a calculada 1.000%" in result.errors[0].message


def test_generated_empty_pdf():
    result = read(pdf([[(30, 100, "Sem tabela")]]))
    assert not result.ok and "nenhum valor" in result.errors[0].message
