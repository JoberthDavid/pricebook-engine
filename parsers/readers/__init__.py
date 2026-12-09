"""
Leitores de planilha (docs/arquitetura-parser.md, 5.4).

Um leitor transforma os bytes do arquivo em linhas de células. Ele não
interpreta nada: código, dinheiro e quantidade são tipados pelo parser,
com as funções de `structures`.

Para que os leitores sejam intercambiáveis, os dois entregam as mesmas
células, normalizadas por `normalize_cell`:

- célula vazia vira `None` (o calamine devolve "", o openpyxl `None`);
- número sem parte fracionária vira `int` (no xlsx, o calamine devolve
  todo número como float, e o openpyxl devolve int quando não há casa
  decimal);
- data e hora à meia-noite viram `date` (o calamine já devolve `date`, o
  openpyxl devolve `datetime`);
- o resto passa como veio (texto sem `strip`, float, bool…).

Cada linha vem com o número que o Excel mostra (`Row.number`, a partir
de 1), sem as células vazias do fim. Linhas vazias no meio aparecem com
`cells == ()`. As do fim da planilha são descartadas.

Leitor padrão: python-calamine (decisão D3). O openpyxl fica como
reserva e é comparado com ele na suíte de testes.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import datetime, time
from typing import NamedTuple, Protocol

DEFAULT_READER = "calamine"


class Row(NamedTuple):
    number: int  # 1-based, como no Excel
    cells: tuple[object, ...]


class SheetReader(Protocol):
    name: str

    def sheet_names(self, content: bytes) -> list[str]: ...

    def iter_rows(self, content: bytes, sheet: str | None = None) -> Iterator[Row]: ...


def normalize_cell(value: object) -> object:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, datetime) and value.time() == time(0):
        return value.date()
    return value


def normalized_rows(raw_rows: Iterable[Iterable[object]]) -> Iterator[Row]:
    """
    Aplica `normalize_cell`, numera as linhas a partir de 1, tira as
    células vazias do fim de cada linha e descarta as linhas vazias do
    fim da planilha.
    """
    pending_empty: list[int] = []
    for number, raw in enumerate(raw_rows, start=1):
        cells = [normalize_cell(value) for value in raw]
        while cells and cells[-1] is None:
            cells.pop()
        if not cells:
            pending_empty.append(number)
            continue
        for empty in pending_empty:
            yield Row(empty, ())
        pending_empty.clear()
        yield Row(number, tuple(cells))


def get_reader(name: str = DEFAULT_READER) -> SheetReader:
    # Importados aqui para que um leitor sem a biblioteca instalada não
    # impeça o uso do outro.
    if name == "calamine":
        from parsers.readers.calamine import CalamineReader

        return CalamineReader()
    if name == "openpyxl":
        from parsers.readers.openpyxl import OpenpyxlReader

        return OpenpyxlReader()
    raise ValueError(f"leitor desconhecido: {name!r} (use 'calamine' ou 'openpyxl')")


READERS = ("calamine", "openpyxl")

__all__ = [
    "DEFAULT_READER",
    "READERS",
    "Row",
    "SheetReader",
    "get_reader",
    "normalize_cell",
    "normalized_rows",
]
