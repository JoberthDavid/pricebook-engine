"""Leitor de PDF: palavras, linhas, páginas e erros de leitura."""

import pytest

from parsers.base import ReadError
from parsers.readers import pdf as reader
from parsers.testing import pdf

pytest.importorskip("pdfplumber")


def test_words_lines_and_positions():
    content = pdf([[(30, 50, "P9801"), (60, 50, "Ajudante"), (540, 50.8, "15,5221"), (60, 59, "especializado")]])
    lines = list(reader.iter_lines(content))

    assert [line.text for line in lines] == ["P9801 Ajudante 15,5221", "especializado"]
    first = lines[0]
    assert first.page == 1 and first.words[0].x0 == pytest.approx(30, abs=0.5)
    assert [w.text for w in first.between(50, 500)] == ["Ajudante"]
    assert first.find("15,5221").x0 == pytest.approx(540, abs=0.5)
    assert first.find("ausente") is None


def test_pages_one_by_one_and_range():
    content = pdf([[(30, 50, "um")], [(30, 50, "dois")], [(30, 50, "três")]])
    assert reader.page_count(content) == 3
    assert [[line.text for line in page] for page in reader.iter_pages(content, first=2)] == [["dois"], ["três"]]
    assert [line.page for line in reader.iter_lines(content, first=1, last=2)] == [1, 2]


def test_not_a_pdf():
    with pytest.raises(ReadError, match="não foi possível abrir o PDF"):
        reader.page_count(b"isto nao e pdf")
