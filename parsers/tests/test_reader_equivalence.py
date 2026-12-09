"""
Equivalência entre os leitores nas planilhas reais (critério da fase 2).

Lê cada planilha dos casos de referência com o calamine e com o openpyxl
e exige as mesmas linhas, com as mesmas células. É o que permite usar o
calamine como padrão e o openpyxl como reserva (decisão D3).

Leva uns 25 s, quase todos do openpyxl no analítico. Precisa dos dois
leitores instalados.
"""

from pathlib import Path

import pytest

from parsers.readers import get_reader

pytest.importorskip("python_calamine")
pytest.importorskip("openpyxl")

CASES = Path(__file__).resolve().parents[2] / "ingestion" / "tests" / "reference_cases"
FILES = sorted(CASES.glob("*/*.xlsx"))


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_calamine_and_openpyxl_read_the_same_cells(path):
    content = path.read_bytes()
    calamine = get_reader("calamine")
    openpyxl = get_reader("openpyxl")

    assert calamine.sheet_names(content) == openpyxl.sheet_names(content)

    for sheet in calamine.sheet_names(content):
        a = list(calamine.iter_rows(content, sheet))
        b = list(openpyxl.iter_rows(content, sheet))
        differences = [
            f"linha {x.number}/{y.number}: calamine={x.cells!r} openpyxl={y.cells!r}"
            for x, y in zip(a, b)
            if x != y
        ]
        assert len(a) == len(b), f"{sheet}: {len(a)} linhas no calamine, {len(b)} no openpyxl"
        assert not differences, f"{sheet}:\n" + "\n".join(differences[:10])


def test_there_are_real_files():
    assert len(FILES) >= 7
