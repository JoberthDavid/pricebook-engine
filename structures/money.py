"""
Conversão de células para `Decimal`: o único ponto de conversão de
dinheiro e quantidades.

- `Decimal` e `int`: diretos.
- `float` (como o xlsx guarda qualquer número): `Decimal(repr(cell))`.
  O `repr` é a representação decimal mais curta que reproduz o float,
  que é o valor que o Excel mostra. `Decimal(cell)` exporia o erro
  binário (0.1 viraria 0.1000000000000000055511151231257827…).
- Texto: dois formatos aceitos, decididos pela vírgula.
  - Com vírgula, formato brasileiro: "1.234,56", "1234,56", "-0,5".
    O ponto só pode separar milhares.
  - Sem vírgula, ponto decimal: "1234.56", "-0.5", "12". Um ponto só
    é decimal, então "1.234" é 1.234. Com mais de um ponto, eles só
    podem separar milhares: "1.234.567" é 1234567.
- Vazio (`None` ou texto em branco): `None` se `allow_empty`, senão erro.
- `dash_as_zero`: "-" vale zero. Os sintéticos atuais fazem isso nas
  colunas numéricas (`replace("-", 0)`).

Qualquer outro caso levanta `InvalidValue`, que carrega um `ParseIssue`
pronto. O parser captura, guarda o problema e segue para a próxima
linha.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation

from structures.records import SourceRef
from structures.result import ParseIssue

_BRAZILIAN = re.compile(r"-?(?:\d{1,3}(?:\.\d{3})+|\d+),\d+|-?\d{1,3}(?:\.\d{3})+")
_DOT_DECIMAL = re.compile(r"-?\d+(?:\.\d+)?")

ZERO = Decimal(0)


class InvalidValue(ValueError):
    def __init__(self, issue: ParseIssue):
        super().__init__(issue.message)
        self.issue = issue


def _fail(cell: object, field: str, origin: SourceRef | None, reason: str) -> InvalidValue:
    return InvalidValue(
        ParseIssue.error(f"{field}: {reason} ({cell!r})", origin=origin, column=field)
    )


def to_decimal(
    cell: object,
    *,
    field: str,
    origin: SourceRef | None = None,
    allow_empty: bool = False,
    dash_as_zero: bool = False,
) -> Decimal | None:
    if cell is None or (isinstance(cell, str) and not cell.strip()):
        if allow_empty:
            return None
        raise _fail(cell, field, origin, "valor vazio")

    if isinstance(cell, bool):
        raise _fail(cell, field, origin, "booleano não é número")

    if isinstance(cell, Decimal):
        if not cell.is_finite():
            raise _fail(cell, field, origin, "número não finito")
        return cell

    if isinstance(cell, int):
        return Decimal(cell)

    if isinstance(cell, float):
        if not math.isfinite(cell):
            raise _fail(cell, field, origin, "número não finito")
        return Decimal(repr(cell))

    if isinstance(cell, str):
        text = cell.strip()
        if dash_as_zero and text == "-":
            return ZERO
        if "," in text:
            if not _BRAZILIAN.fullmatch(text):
                raise _fail(cell, field, origin, "formato numérico não reconhecido")
            text = text.replace(".", "").replace(",", ".")
        elif not _DOT_DECIMAL.fullmatch(text):
            # Mais de um ponto e nenhuma vírgula: só pode ser milhar.
            if _BRAZILIAN.fullmatch(text):
                text = text.replace(".", "")
            else:
                raise _fail(cell, field, origin, "formato numérico não reconhecido")
        try:
            return Decimal(text)
        except InvalidOperation:  # pragma: no cover - os padrões já filtram
            raise _fail(cell, field, origin, "formato numérico não reconhecido") from None

    raise _fail(cell, field, origin, f"tipo de célula inválido ({type(cell).__name__})")
