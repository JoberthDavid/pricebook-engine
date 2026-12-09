"""
Leitor de PDF com texto (não escaneado): palavras e linhas com posição.

Um PDF não tem células. O que existe são caracteres desenhados em posições
da página. Este leitor agrupa os caracteres em palavras e as palavras em
linhas visuais, e devolve cada palavra com a sua posição horizontal, para
que o parser atribua cada uma à sua coluna.

Duas regras, tiradas dos PDFs do SICRO de 2017 ("Microsoft: Print To
PDF"):

- Os caracteres de espaço são ignorados, e as palavras são separadas só
  pela distância entre as letras (`X_TOLERANCE`). Esses PDFs desenham
  espaços por cima dos dígitos, e usar o espaço como separador partia
  números ("15,5221" saía como "1" e "5,5221").
- Palavras cujo topo difere em até `LINE_TOLERANCE` pontos ficam na mesma
  linha.

Usa pdfplumber (decisão do projeto: mais simples de manter, mais lento).
As páginas são lidas uma a uma e liberadas, para o analítico de 6.060
páginas não acumular memória.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from dataclasses import dataclass

from parsers.base import ReadError

X_TOLERANCE = 1.0  # o espaço entre palavras tem ~1,7 pt nesses PDFs
Y_TOLERANCE = 2.0
LINE_TOLERANCE = 1.5


@dataclass(frozen=True, slots=True)
class Word:
    text: str
    x0: float
    x1: float
    top: float


@dataclass(frozen=True, slots=True)
class Line:
    page: int  # 1-based
    top: float
    words: tuple[Word, ...]

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)

    def between(self, x_min: float, x_max: float) -> tuple[Word, ...]:
        """Palavras que começam em [x_min, x_max)."""
        return tuple(word for word in self.words if x_min <= word.x0 < x_max)

    def find(self, text: str) -> Word | None:
        return next((word for word in self.words if word.text == text), None)


def _open(content: bytes):
    try:
        import pdfplumber
    except ImportError:  # pragma: no cover - depende do ambiente
        raise ReadError("pdfplumber não está instalado (veja requirements.txt)") from None
    try:
        return pdfplumber.open(io.BytesIO(content))
    except Exception as error:
        raise ReadError(f"não foi possível abrir o PDF: {error}") from error


def _lines(page, number: int) -> list[Line]:
    without_spaces = page.filter(lambda obj: not (obj.get("object_type") == "char" and obj.get("text", "").isspace()))
    raw = without_spaces.extract_words(x_tolerance=X_TOLERANCE, y_tolerance=Y_TOLERANCE, keep_blank_chars=False)
    words = sorted((Word(w["text"], w["x0"], w["x1"], w["top"]) for w in raw), key=lambda w: (w.top, w.x0))

    groups: list[list[Word]] = []
    for word in words:
        if groups and abs(groups[-1][0].top - word.top) <= LINE_TOLERANCE:
            groups[-1].append(word)
        else:
            groups.append([word])
    return [
        Line(page=number, top=min(w.top for w in group), words=tuple(sorted(group, key=lambda w: w.x0)))
        for group in groups
    ]


def page_count(content: bytes) -> int:
    with _open(content) as pdf:
        return len(pdf.pages)


def iter_pages(content: bytes, *, first: int = 1, last: int | None = None) -> Iterator[list[Line]]:
    """As linhas de cada página, de cima para baixo, página a página."""
    pdf = _open(content)
    try:
        pages = pdf.pages
        end = len(pages) if last is None else min(last, len(pages))
        for number in range(first, end + 1):
            page = pages[number - 1]
            try:
                yield _lines(page, number)
            except Exception as error:
                raise ReadError(f"não foi possível ler a página {number} do PDF: {error}") from error
            finally:
                page.close()
    finally:
        pdf.close()


def iter_lines(content: bytes, **pages) -> Iterator[Line]:
    for lines in iter_pages(content, **pages):
        yield from lines
