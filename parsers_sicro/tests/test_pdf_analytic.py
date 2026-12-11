"""
Analítico do SICRO em PDF. `AN-amostra.pdf` tem 5 páginas do analítico de
DF 01/2017 (o arquivo inteiro, 6.060 páginas e 47 MB, fica fora do
repositório), escolhidas pelos casos de leitura:

    1  0307731  sem FIC, sem equipamentos, tempo fixo e momento rodoviário
    2  0606437  seção A sem título, descrições em duas linhas
    3  2003560  atividades auxiliares com descrição em duas linhas
    4  2003868  com FIC
    5  2809219  transporte ferroviário, código centrado entre linhas
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from parsers.base import ParseContext
from parsers.testing import pdf
from parsers_sicro.identify import identify
from parsers_sicro.pdf_analytic import SicroAnalyticPdfParser

pytest.importorskip("pdfplumber")

CASE = Path(__file__).resolve().parents[2] / "ingestion" / "tests" / "reference_cases" / "df-2017-01"
CONTEXT = ParseContext("SC", "AN", "DF", "ON", date(2017, 1, 1))


@pytest.fixture(scope="module")
def sample():
    return SicroAnalyticPdfParser().parse((CASE / "AN-amostra.pdf").read_bytes(), CONTEXT)


def inputs(composition):
    return [(i.kind, i.code, i.quantity, i.unit, i.use, i.proprietary_code) for i in composition.inputs]


def test_sample_compositions(sample):
    assert sample.ok and sample.issues == ()
    assert [(c.code, c.unit, c.production, c.fic, c.group) for c in sample.compositions] == [
        ("0307731", "dm³", Decimal("2.00"), Decimal(0), "03"),
        ("0606437", "m", Decimal("1.02"), Decimal(0), "06"),
        ("2003560", "m", Decimal("1.00"), Decimal(0), "20"),
        ("2003868", "m³", Decimal("5.00"), Decimal("0.00803"), "20"),
        ("2809219", "km", Decimal("0.16"), Decimal(0), "28"),
    ]
    assert sample.compositions[0].origin.sheet == "página 1"
    # Descrição da composição em duas linhas.
    assert sample.compositions[2].description == (
        "Dreno longitudinal profundo para corte em solo - DPS 03 - tubo de concreto perfurado, "
        "areia extraída e brita produzida - madeira com utilização de 5 vezes"
    )


def test_sample_inputs_by_section(sample):
    first = sample.compositions[0]
    assert inputs(first) == [
        ("MO", "P9821", Decimal("2.00000"), "h", None, None),
        ("MA", "M0798", Decimal("1.00000"), "dm³", None, None),
        ("MA", "M0786", Decimal("0.00750"), "m³", None, None),
        ("TF", "5914655", Decimal("0.00530"), "t", None, "M0798"),
        ("TF", "5915474", Decimal("0.00008"), "t", None, "M0786"),
        ("LN", "5914449", Decimal("0.00530"), "tkm", None, "M0798"),
        ("RP", "5914464", Decimal("0.00530"), "tkm", None, "M0798"),
        ("PV", "5914479", Decimal("0.00530"), "tkm", None, "M0798"),
        ("LN", "5915322", Decimal("0.00008"), "tkm", None, "M0786"),
        ("RP", "5915323", Decimal("0.00008"), "tkm", None, "M0786"),
        ("PV", "5915324", Decimal("0.00008"), "tkm", None, "M0786"),
    ]
    equipment = sample.compositions[1].inputs[:2]
    assert [(i.kind, i.code, i.quantity, i.unit, i.use) for i in equipment] == [
        ("EQ", "E9686", Decimal("1.00000"), "h", Decimal("1.00")),
        ("EQ", "E9740", Decimal("2.00000"), "h", Decimal("1.00")),
    ]
    assert equipment[1].description.endswith("de 1 x 1 x 1 m e capacidade de 2 t")
    auxiliary = [i for i in sample.compositions[2].inputs if i.kind == "AX"]
    assert [i.code for i in auxiliary] == ["4816019", "4816012", "4816105", "4805757", "4816119"]
    assert auxiliary[2].description == "Confecção de tubos de concreto perfurado D = 0,20 m - areia extraída e brita produzida"


def test_sample_rail_transport_with_centered_code(sample):
    rail = sample.compositions[4]
    by_item = {(i.kind, i.proprietary_code): i for i in rail.inputs if i.kind in ("TF", "FO")}
    # M2281: código e quantidade centrados entre as duas linhas da descrição;
    # no momento de transporte, unidade e código ficam na linha de cima.
    assert (by_item["TF", "M2281"].code, by_item["TF", "M2281"].quantity) == ("5909123", Decimal("190.43808"))
    assert (by_item["FO", "M2281"].code, by_item["FO", "M2281"].quantity, by_item["FO", "M2281"].unit) == (
        "5909129",
        Decimal("190.43808"),
        "tkm",
    )
    assert by_item["FO", "M2281"].description == (
        "Dormente de madeira, padrão bitola larga de 17 x 24 x 280 cm - Vagão plataforma 100 t"
    )
    assert [i.kind for i in rail.inputs].count("FO") == 4


def test_identification():
    found = identify((CASE / "AN-amostra.pdf").read_bytes())
    assert (found.type_file, found.uf, found.data_base) == ("AN", "DF", date(2017, 1, 1))


# ----------------------------------------------------------------------
# PDFs gerados
# ----------------------------------------------------------------------


def page(*body, fic=None, code="0307731"):
    banner = [(19, 46, "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO"), (290, 46, "Distrito Federal")]
    if fic:
        banner += [(413, 46, "FIC"), (439, 46, fic)]
    return (
        banner
        + [(19, 55, "Custo Unitário de Referência"), (290, 55, "Janeiro/2017"), (412, 55, "Produção da equipe"), (501, 55, "2,00"), (516, 55, "un")]
        + [(19, 63, code), (50, 63, "Composição de teste"), (493, 63, "Valores em reais (R$)")]
        + [item for part in body for item in part]
    )  # fmt: skip


def workmen(top, *rows):
    header = [(19, top, "B - MÃO DE OBRA"), (249, top, "Quantidade"), (297, top, "Unidade"), (384, top, "Custo Horário")]
    lines = []
    for offset, (code, description, quantity, unit) in enumerate(rows, start=1):
        y = top + 8 * offset
        lines += [(25, y, code), (50, y, description), (255, y, quantity), (308, y, unit), (400, y, "1,0000")]
    return header + lines + [(375, top + 8 * (len(rows) + 1), "Custo horário total de mão de obra")]


def test_generated_page_with_fic_and_loose_line():
    content = pdf([page(workmen(100, ("P9801", "Ajudante", "1,50000", "h"), ("P9824", "Servente", "2,00000", "h")), [(50, 112, "de obra")], fic="0,01")])
    result = SicroAnalyticPdfParser().parse(content, CONTEXT)

    assert result.ok, result.issues
    (composition,) = result.compositions
    assert (composition.fic, composition.production, composition.unit) == (Decimal("0.01"), Decimal("2.00"), "un")
    assert [(i.code, i.quantity, i.description) for i in composition.inputs] == [
        ("P9801", Decimal("1.50000"), "Ajudante de obra"),  # 4 pt abaixo de P9801, 4 acima de P9824: fica com a de cima
        ("P9824", Decimal("2.00000"), "Servente"),
    ]


def test_generated_bad_composition_is_skipped():
    good = page(workmen(100, ("P9801", "Ajudante", "1,0", "h")), code="0307732")
    content = pdf(
        [
            page(workmen(100, ("M0001", "Fora da seção", "1,0", "h"), ("P9801", "Sem unidade", "1,0", ""))),
            good,
            [(19, 46, "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO")],
        ]
    )
    result = SicroAnalyticPdfParser().parse(content, CONTEXT)

    assert result.ok and result.skip_bad_compositions
    assert [c.code for c in result.compositions] == ["0307732"]
    assert result.skipped == ("0307731", "?")
    assert [(w.origin.sheet, w.message) for w in result.warnings] == [
        ("página 1", "composição 0307731 ignorada: composição 0307731, mão de obra M0001: código fora do padrão da seção B"),
        ("página 1", "composição 0307731 ignorada: composição 0307731, mão de obra P9801: coluna 'unidade' vazia"),
        ("página 3", "bloco de composição ignorado: composição sem a linha 'Custo Unitário de Referência' e a do código, logo depois do título"),
    ]


def test_generated_nothing_usable_is_refused():
    content = pdf([page(workmen(100, ("M0001", "Fora da seção", "1,0", "h")))])
    result = SicroAnalyticPdfParser().parse(content, CONTEXT)

    assert not result.ok and result.compositions == ()
    assert [e.message for e in result.errors] == ["nenhuma composição aproveitável no PDF"]


# ----------------------------------------------------------------------
# Quantidade em branco: custo total ÷ custo unitário da linha
# ----------------------------------------------------------------------

from dataclasses import replace  # noqa: E402

from parsers.readers import pdf as pdf_reader  # noqa: E402
from parsers_sicro import pdf_analytic  # noqa: E402

# (página, código do insumo): a quantidade some da primeira linha desse insumo no PDF de amostra.
BLANKS = {(1, "P9821"), (1, "M0786"), (2, "E9740")}


@pytest.fixture
def blank_quantities(monkeypatch):
    """O PDF de amostra com a coluna Quantidade em branco em três linhas (como no PDF publicado)."""
    original = pdf_analytic._lines

    def lines(content):
        done = set()
        for line in original(content):
            words = line.line.words
            key = (line.line.page, words[0].text)
            if key in BLANKS and key not in done:  # só a primeira linha do insumo (as de transporte ficam)
                done.add(key)
                kept = tuple(w for w in words if not (250 <= w.x0 < 262))
                line = replace(line, line=pdf_reader.Line(line.line.page, line.line.top, kept))
            yield line

    monkeypatch.setattr(pdf_analytic, "_lines", lines)
    return (CASE / "AN-amostra.pdf").read_bytes()


def test_blank_quantity_skips_the_composition_by_default(blank_quantities):
    result = SicroAnalyticPdfParser().parse(blank_quantities, CONTEXT)
    codes = [c.code for c in result.compositions]
    assert "0307731" not in codes and "0606437" not in codes
    messages = [i.message for i in result.issues]
    assert any("composição 0307731, mão de obra P9821: coluna 'quantidade' vazia" in m for m in messages)
    assert not any("tentativa" in m for m in messages)


def test_blank_quantity_derived_from_the_line_cost(blank_quantities):
    context = replace(CONTEXT, derive_missing_quantity=True)
    result = SicroAnalyticPdfParser().parse(blank_quantities, context)
    by_code = {c.code: c for c in result.compositions}

    first = {i.code: i.quantity for i in by_code["0307731"].inputs}
    assert first["P9821"] == Decimal("2.00000")  # 37,4904 ÷ 18,7452 (o PDF parte o 18,7452 em duas palavras)
    assert first["M0786"] == Decimal("0.00750")  # 1,1761 ÷ 156,8100
    warnings = [i.message for i in result.warnings]
    assert any(
        "P9821: quantidade em branco, calculada pelo custo da linha: custo total 37,4904 ÷ custo unitário 18,7452 = 2,00000"
        in m
        for m in warnings
    )

    # Equipamento não é recalculado: a composição continua ignorada, sem tentativa.
    assert "0606437" not in by_code
    messages = [i.message for i in result.issues]
    assert any("equipamento E9740: coluna 'quantidade' vazia" in m and "tentativa" not in m for m in messages)


def _row(*values):
    """Uma linha de material: código, descrição, unidade e os valores (x0, texto) à direita."""
    words = [pdf_reader.Word("M0798", 24, 46, 100), pdf_reader.Word("Apoio", 50, 66, 100), pdf_reader.Word("dm³", 304, 316, 100)]
    words += [pdf_reader.Word(text, x0, x0 + 4.2 * len(text), 100) for x0, text in values]
    line = pdf_analytic._Line(pdf_reader.Line(1, 100, tuple(words)), 5)
    return pdf_analytic._Row("M0798", line, [line])


HEADERS = [
    pdf_reader.Word(text, x0, x0 + 20, 90)
    for text, x0 in (("Quantidade", 249), ("Unidade", 297), ("Preço", 383), ("Unitário", 401), ("Custo", 534), ("Unitário", 553))
]


def test_quantity_from_cost_failures():
    derive = pdf_analytic._quantity_from_cost
    assert derive(_row((395, "60,2054"), (552, "60,2054")), HEADERS) == (
        "1,00000",
        "custo total 60,2054 ÷ custo unitário 60,2054 = 1,00000",
    )
    assert derive(_row((395, "0,0000"), (552, "1,0000")), HEADERS) == (None, "custo unitário zero (custo total 1,0000)")
    assert derive(_row((552, "1,0000")), HEADERS)[1] == "esperados custo unitário e custo total na linha; encontrados: 1,0000"
    assert derive(_row((395, "1.000,0000"), (552, "0,0001")), HEADERS)[0] is None  # quantidade arredonda para zero
    assert derive(_row(), [])[1] == "a seção não tem colunas de custo"
