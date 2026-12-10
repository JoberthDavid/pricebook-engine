"""Leitor das planilhas de preços de produtos asfálticos da ANP (por UF e por região)."""

from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from parsers.testing import xlsx
from parsers_anp.reader import REGION, STATE, normalize_label, parse_price, read

DATA = Path(__file__).parent / "data"


def load(name):
    return read((DATA / f"preco-asfalto-{name}.xlsx").read_bytes())


def test_state_file():
    result = load("uf")
    assert result.ok and result.scope == STATE and result.issues == ()
    assert (len(result.values), result.missing) == (10683, 108603)
    assert (result.months[0], result.months[-1]) == (date(2013, 1, 1), date(2026, 10, 1))
    # só 16 UFs têm preço publicado em algum mês; as outras 11 aparecem sempre com "-"
    assert len({v.locality for v in result.values}) == 16
    assert len({v.key for v in result.values}) == 19  # dos 32 produtos, 13 nunca têm preço por UF
    first = result.values[0]
    assert (first.label, first.locality, first.month, first.price) == (
        "ASFALTOS DILUÍDOS CM-30", "AM", date(2013, 1, 1), Decimal("1.453527"),
    )  # fmt: skip


def test_region_file():
    result = load("regiao")
    assert result.ok and result.scope == REGION and result.issues == ()
    assert (len(result.values), result.missing) == (18000, 15132)
    assert (result.months[0], result.months[-1]) == (date(2008, 11, 1), date(2026, 10, 1))
    assert Counter(v.locality for v in result.values).keys() == {"N", "NE", "CO", "SE", "S", "BR"}
    cap = {v.locality: v.price for v in result.values if v.key == "CIMENTOS ASFALTICOS CAP 50 70" and v.month == date(2026, 10, 1)}
    assert set(cap) == {"N", "NE", "CO", "SE", "S", "BR"}


def test_merged_names_never_overlap():
    """SBS 55-75 (até ago/2015) e 55-75-E (de set/2015): o mesmo produto, sem mês em comum."""
    for name in ("uf", "regiao"):
        months = {}
        for v in load(name).values:
            months.setdefault(v.key, set()).add(v.month)
        for old, new in (("55 75", "55 75 E"), ("60 85", "60 85 E"), ("65 90", "65 90 E")):
            sbs = months.get(f"CIMENTO ASFALTICO MODIFICADO POR POLIMERO SBS {old}", set())
            e = months[f"CAP MODIFICADO POR POLIMERO {new}"]
            assert not sbs & e
            assert not sbs or max(sbs) < min(e)


HEADER = [["PREÇO MÉDIO"], [], ["Mês", "Produto", "Estado", "Preço"]]


def test_generated_errors():
    rows = HEADER + [
        [date(2024, 1, 1), "CAP 50/70", "Goiás", 2.5],
        [date(2024, 1, 1), "CAP 50/70", "Goiás", 2.6],
        [date(2024, 1, 1), "CAP 50/70", "Atlântida", 2.6],
        [date(2024, 1, 1), "CAP 50/70", "Bahia", "abc"],
        [date(2024, 1, 1), "CAP 50/70", "Pará", "-"],
        ["Nota 1: preços sem ICMS."],
    ]
    result = read(xlsx(rows))
    assert [v.price for v in result.values] == [Decimal("2.500000")]
    assert result.missing == 1
    messages = [i.message for i in result.errors]
    assert any("repetido" in m for m in messages)
    assert any("Atlântida" in m for m in messages)
    assert any("inválido" in m for m in messages)


def test_generated_unknown_header():
    result = read(xlsx([["Produto", "Preço"], ["CAP", 1.0]]))
    assert not result.ok and "cabeçalho" in result.errors[0].message


def test_helpers():
    assert normalize_label("EMULSÕES ASF. MOD. POR POLÍMEROS RR1C-E") == "EMULSOES ASF MOD POR POLIMEROS RR1C E"
    assert parse_price("-") is None and parse_price("***") is None and parse_price(None) is None
    assert parse_price(1.23456789) == Decimal("1.234568")
    assert parse_price("3.245,41") == Decimal("3245.410000")
    assert parse_price("x") == "erro"
