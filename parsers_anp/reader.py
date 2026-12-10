"""
Leitor das planilhas de preços de produtos asfálticos da ANP.

Dois formatos (aba "Relatorio", cabeçalho na linha 8):

    Por UF:      Mês | Produto | Estado | Preço
                 2013-01-01 | CIMENTOS ASFÁLTICOS CAP-50-70 | Goiás | 2,0345...
    Por região:  Produto | Mês | Norte | Nordeste | Centro-Oeste | Sudeste | Sul | Brasil

- O formato é reconhecido pelo cabeçalho; outro cabeçalho é erro.
- Preço sem dado: "-" (UF: menos de 3 distribuidoras ou sem venda) e
  "***" (região: sem comercialização). Não é zero: o mês fica sem preço
  (`missing` conta quantos).
- Preços em R$/kg, com a precisão do Excel; guardados com PRICE_PLACES
  casas decimais.
- Linhas de nota no fim ("Nota 1: ...", "***: Sem comercialização.")
  são ignoradas.
- Erros: estado desconhecido, preço que não é número, mês que não é
  data, o mesmo produto, local e mês duas vezes.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from parsers.readers import get_reader
from structures.choices import UF
from structures.records import SourceRef
from structures.result import ParseIssue

PRICE_PLACES = Decimal("0.000001")
STATE = "UF"
REGION = "RG"
EMPTY = {"-", "***"}

REGIONS = {"NORTE": "N", "NORDESTE": "NE", "CENTRO OESTE": "CO", "SUDESTE": "SE", "SUL": "S", "BRASIL": "BR"}
REGION_NAMES = {"N": "Norte", "NE": "Nordeste", "CO": "Centro-Oeste", "SE": "Sudeste", "S": "Sul", "BR": "Brasil"}


def normalize_label(text: str) -> str:
    """Maiúsculas, sem acentos; o que não é letra ou número vira espaço."""
    text = unicodedata.normalize("NFKD", str(text).upper())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]", " ", text)).strip()


STATES = {normalize_label(name): code for code, name in UF}


@dataclass(frozen=True)
class PriceValue:
    label: str  # nome do produto como está na planilha
    key: str  # normalize_label(label)
    scope: str  # STATE ou REGION
    locality: str  # sigla da UF ou da região (N, NE, CO, SE, S, BR)
    month: date
    price: Decimal  # R$/kg
    origin: SourceRef


@dataclass(frozen=True)
class PriceReadResult:
    scope: str | None
    values: tuple[PriceValue, ...]
    missing: int  # células sem preço ("-" ou "***")
    issues: tuple[ParseIssue, ...]

    @property
    def errors(self) -> tuple[ParseIssue, ...]:
        return tuple(i for i in self.issues if i.is_error)

    @property
    def warnings(self) -> tuple[ParseIssue, ...]:
        return tuple(i for i in self.issues if not i.is_error)

    @property
    def ok(self) -> bool:
        return not self.errors and bool(self.values)

    @property
    def months(self) -> tuple[date, ...]:
        return tuple(sorted({v.month for v in self.values}))


def parse_price(cell) -> Decimal | None | str:
    """Decimal, None (sem preço) ou "erro"."""
    if cell is None or (isinstance(cell, str) and cell.strip() in EMPTY):
        return None
    if isinstance(cell, bool):
        return "erro"
    if isinstance(cell, (int, float)):
        return Decimal(repr(cell)).quantize(PRICE_PLACES)
    text = str(cell).strip()
    if re.fullmatch(r"-?\d+(?:\.\d{3})*,\d+|-?\d+(?:[.,]\d+)?", text):
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        return Decimal(text).quantize(PRICE_PLACES)
    return "erro"


def _month(cell) -> date | None:
    if isinstance(cell, date):
        return date(cell.year, cell.month, 1)
    return None


def _header(cells) -> str | None:
    names = [normalize_label(c) if isinstance(c, str) else "" for c in cells]
    if names[:4] == ["MES", "PRODUTO", "ESTADO", "PRECO"]:
        return STATE
    if names[:2] == ["PRODUTO", "MES"] and names[2:] and all(n in REGIONS for n in names[2:]):
        return REGION
    return None


def _is_note(cells) -> bool:
    first = cells[0] if cells else None
    rest = [c for c in cells[1:] if c is not None]
    return isinstance(first, str) and not rest and not isinstance(first, date)


def read(content: bytes, sheet_name: str = "planilha") -> PriceReadResult:
    rows = list(get_reader().iter_rows(content))
    issues: list[ParseIssue] = []
    scope = None
    regions: list[str] = []
    start = None
    for index, row in enumerate(rows):
        scope = _header(row.cells)
        if scope:
            start = index + 1
            if scope == REGION:
                regions = [REGIONS[normalize_label(c)] for c in row.cells[2:]]
            break
    if scope is None:
        issue = ParseIssue.error(
            "cabeçalho não encontrado: esperado 'Mês | Produto | Estado | Preço' (por UF) ou "
            "'Produto | Mês | Norte | ... | Brasil' (por região)"
        )
        return PriceReadResult(None, (), 0, (issue,))

    values: list[PriceValue] = []
    seen: set[tuple[str, str, date]] = set()
    missing = 0

    def add(label, locality, month, cell, origin):
        nonlocal missing
        price = parse_price(cell)
        if price is None:
            missing += 1
            return
        if price == "erro":
            issues.append(ParseIssue.error(f"preço inválido: {cell!r}", origin=origin, subject=label))
            return
        key = normalize_label(label)
        if (key, locality, month) in seen:
            issues.append(
                ParseIssue.error(f"preço repetido para {label}, {locality}, {month:%m/%Y}", origin=origin, subject=label)
            )
            return
        seen.add((key, locality, month))
        values.append(PriceValue(label.strip(), key, scope, locality, month, price, origin))

    for row in rows[start:]:
        cells = list(row.cells)
        if not cells or _is_note(cells):
            continue
        origin = SourceRef(sheet_name, row.number)
        if scope == STATE:
            cells += [None] * (4 - len(cells))
            month, label, state, cell = cells[:4]
            month = _month(month)
            if month is None or not isinstance(label, str):
                issues.append(ParseIssue.error(f"linha fora do formato: {cells[:4]!r}", origin=origin))
                continue
            locality = STATES.get(normalize_label(state or ""))
            if locality is None:
                issues.append(ParseIssue.error(f"estado desconhecido: {state!r}", origin=origin, subject=label))
                continue
            add(label, locality, month, cell, origin)
        else:
            cells += [None] * (2 + len(regions) - len(cells))
            label, month = cells[0], _month(cells[1])
            if month is None or not isinstance(label, str):
                issues.append(ParseIssue.error(f"linha fora do formato: {cells[:2]!r}", origin=origin))
                continue
            for locality, cell in zip(regions, cells[2:]):
                add(label, locality, month, cell, origin)

    if not values and not issues:
        issues.append(ParseIssue.error("nenhum preço encontrado"))
    return PriceReadResult(scope, tuple(values), missing, tuple(issues))
