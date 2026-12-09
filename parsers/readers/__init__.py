"""
Leitor de planilha (docs/arquitetura-parser.md, 5.4).

Um leitor transforma os bytes do arquivo em linhas de células. Ele não
interpreta nada: código, dinheiro e quantidade são tipados pelo parser,
com as funções de `structures`.

O leitor é o python-calamine (decisão D3; desde a fase 7, o único). O
protocolo `SheetReader` continua, para que outro leitor possa entrar sem
mudar os parsers. As células saem normalizadas por `normalize_cell`:

- célula vazia vira `None` (o calamine devolve "");
- número sem parte fracionária vira `int` (no xlsx, o calamine devolve
  todo número como float);
- data e hora à meia-noite viram `date`;
- o resto passa como veio (texto sem `strip`, float, bool…).

Cada linha vem com o número que o Excel mostra (`Row.number`, a partir
de 1), sem as células vazias do fim. Linhas vazias no meio aparecem com
`cells == ()`. As do fim da planilha são descartadas.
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
    if name == "calamine":
        from parsers.readers.calamine import CalamineReader

        return CalamineReader()
    raise ValueError(f"leitor desconhecido: {name!r} (disponível: calamine)")


READERS = ("calamine",)

__all__ = [
    "DEFAULT_READER",
    "READERS",
    "Row",
    "SheetReader",
    "get_reader",
    "normalize_cell",
    "normalized_rows",
]
