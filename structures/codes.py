"""
Códigos de item: normalização e classificação.

O código é sempre texto. "0307731" e 307731 não são o mesmo código, e
o zero à esquerda precisa sobreviver à leitura da planilha. As planilhas
do SICRO guardam os códigos como texto. O caminho antigo só aplicava
`strip()`, e a normalização daqui faz o mesmo nesse caso. Quando a
célula chega como número, ela é convertida para texto sem inventar
zeros. Quem souber a largura do código (7 dígitos nas composições do
SICRO) pode pedir o preenchimento com `digits`.

Os padrões reproduzem os do código atual: composição `\\d{7}`,
equipamento `[EA]\\d{4}`, mão de obra `P\\d{4}`, material `M\\d{4}`.
"""

from __future__ import annotations

import re
from decimal import Decimal
from enum import Enum


class CodeKind(str, Enum):
    COMPOSITION = "composition"
    EQUIPMENT = "equipment"
    WORKMAN = "workman"
    MATERIAL = "material"

    def __str__(self) -> str:
        return self.value


_PATTERNS: tuple[tuple[CodeKind, re.Pattern[str]], ...] = (
    (CodeKind.COMPOSITION, re.compile(r"\d{7}")),
    (CodeKind.EQUIPMENT, re.compile(r"[EA]\d{4}")),
    (CodeKind.WORKMAN, re.compile(r"P\d{4}")),
    (CodeKind.MATERIAL, re.compile(r"M\d{4}")),
)


class InvalidCode(ValueError):
    pass


def normalize_code(cell: object, *, digits: int | None = None) -> str | None:
    """
    Converte uma célula em código (texto sem espaços nas pontas).

    - `None` ou texto vazio: `None`.
    - Texto: `strip()`, como no caminho antigo.
    - Inteiro, ou float/Decimal sem parte fracionária: o número em texto.
    - `digits`: preenche com zeros à esquerda um código só de dígitos
      mais curto que isso (por exemplo, 307731 com `digits=7` vira
      "0307731").

    Qualquer outra coisa (booleano, número com fração, data…) levanta
    `InvalidCode`: não é código, e adivinhar esconderia um erro de
    leitura.
    """
    if cell is None:
        return None

    if isinstance(cell, bool):
        raise InvalidCode(f"booleano não é código: {cell!r}")

    if isinstance(cell, str):
        text = cell.strip()
    elif isinstance(cell, int):
        text = str(cell)
    elif isinstance(cell, (float, Decimal)):
        if not _is_integral(cell):
            raise InvalidCode(f"número com parte fracionária não é código: {cell!r}")
        text = str(int(cell))
    else:
        raise InvalidCode(f"tipo de célula inválido para código: {type(cell).__name__}")

    if not text:
        return None

    if digits is not None and text.isdigit() and len(text) < digits:
        text = text.zfill(digits)

    return text


def _is_integral(value: float | Decimal) -> bool:
    if isinstance(value, float):
        return value == value and value not in (float("inf"), float("-inf")) and value.is_integer()
    return value.is_finite() and value == value.to_integral_value()


def kind_of(code: str | None) -> CodeKind | None:
    """Tipo do código pelo formato, ou `None` se não for código do SICRO."""
    if not code:
        return None
    for kind, pattern in _PATTERNS:
        if pattern.fullmatch(code):
            return kind
    return None


def is_code(code: str | None, kind: CodeKind | None = None) -> bool:
    found = kind_of(code)
    return found is not None if kind is None else found is kind


def composition_group(code: str) -> str:
    """Grupo da composição: os dois primeiros dígitos, como no código atual."""
    return code[:2]
