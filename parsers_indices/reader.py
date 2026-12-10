"""
Leitor dos PDFs de índices de reajustamento de obras do DNIT.

Formatos encontrados de 1994 a 2026 (todos com texto, sem OCR):

    Descrição dos índices  01/24 02/24 ... 12/24   Variação no mês | Acumulado no ano | Últimos 12 meses
    Terraplenagem dez/2000 = 100   480,943 ... 498,903   0,666  2,983  2,983

- Meses como "jan/05" (até 2012) ou "01/24" (a partir de 2013); um PDF
  pode ter várias tabelas (1994–1996 e 1997–1999 têm uma por ano).
- A base vem no rótulo: "DEZ/2000=100" ou "dez/2000 = 100".
- Em 2000 e 2001, os números ficam na linha de baixo do nome.
- Meses faltando (julho de 1995 e 1996, séries que começam no meio do
  ano, o ano corrente): cada número vai para a coluna de mês cujo título
  está mais perto dele na horizontal; o mês sem número fica vazio.
- Chamada de rodapé colada ao nome ("ADP1"): tirada do nome; a nota do
  rodapé ("1O índice ... foi descontinuado") vira aviso.
- Números no padrão brasileiro ("1.052,513"). Em setembro de 2003 o PDF
  usa ponto decimal ("144.800"): um número sem vírgula com um ponto e
  três casas é lido com o ponto como decimal, com aviso.

Autoconferência: quando a tabela tem a coluna "Variação no mês", ela é
comparada com a variação calculada entre os dois últimos meses lidos da
linha. Diferença acima de VARIATION_TOLERANCE (em pontos percentuais) é
erro: quase sempre um número na coluna errada.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from parsers.readers import pdf
from parsers_indices.names import normalize_label
from structures.records import SourceRef
from structures.result import ParseIssue

MONTHS = {"jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6,
          "jul": 7, "ago": 8, "set": 9, "out": 10, "nov": 11, "dez": 12}  # fmt: skip
VARIATION_TOLERANCE = Decimal("0.0015")

_MONTH_COLUMN = re.compile(r"^(?:(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)|(\d{2}))/(\d{2})$", re.I)
_BASE = re.compile(r"\b(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)/(\d{4})\s*=\s*100\b", re.I)
_BRAZILIAN = re.compile(r"^-?\d{1,3}(?:\.\d{3})*,\d+$|^-?\d+,\d+$")
_DOT_DECIMAL = re.compile(r"^-?\d+\.\d{3}$")
_INTEGER = re.compile(r"^-?\d+$")
_FOOTNOTE_MARK = re.compile(r"^(.*[A-Za-zÀ-ú)])(\d)$")
_FOOTNOTE_TEXT = re.compile(r"^(\d)\s*(?=[A-ZÀ-Ú])")
# Títulos das colunas de variação (o que identifica cada uma).
_VARIATION_WORDS = {"mês": "month", "mes": "month", "ano": "year", "12": "twelve"}


@dataclass(frozen=True)
class IndexValue:
    label: str  # como está no PDF, sem a chamada de rodapé
    key: str  # normalize_label(label)
    base: date  # mês em que a série vale 100
    month: date
    value: Decimal
    origin: SourceRef


@dataclass(frozen=True)
class IndexReadResult:
    values: tuple[IndexValue, ...]
    issues: tuple[ParseIssue, ...]

    @property
    def errors(self) -> tuple[ParseIssue, ...]:
        return tuple(issue for issue in self.issues if issue.is_error)

    @property
    def warnings(self) -> tuple[ParseIssue, ...]:
        return tuple(issue for issue in self.issues if not issue.is_error)

    @property
    def ok(self) -> bool:
        return not self.errors and bool(self.values)

    @property
    def months(self) -> tuple[date, ...]:
        return tuple(sorted({value.month for value in self.values}))


@dataclass
class _Header:
    months: list[tuple[date, float]]  # (mês, centro do título)
    variations: dict[str, float]  # "month"/"year"/"twelve" -> centro do título
    page: int

    @property
    def step(self) -> float:
        centers = [center for _, center in self.months]
        return (centers[-1] - centers[0]) / max(1, len(centers) - 1) or 30.0


def _center(word: pdf.Word) -> float:
    return (word.x0 + word.x1) / 2


def month_column(text: str) -> date | None:
    match = _MONTH_COLUMN.match(text)
    if not match:
        return None
    month = MONTHS[match.group(1).lower()] if match.group(1) else int(match.group(2))
    year = int(match.group(3))
    year += 1900 if year >= 90 else 2000
    return date(year, month, 1) if 1 <= month <= 12 else None


def parse_number(text: str) -> tuple[Decimal, bool] | None:
    """(valor, usou ponto decimal) ou None se não for número."""
    if _BRAZILIAN.match(text):
        return Decimal(text.replace(".", "").replace(",", ".")), False
    if _DOT_DECIMAL.match(text):
        return Decimal(text), True
    if _INTEGER.match(text):
        return Decimal(text), False
    return None


def read(content: bytes) -> IndexReadResult:
    values: list[IndexValue] = []
    issues: list[ParseIssue] = []
    footnotes: dict[str, str] = {}
    marked: dict[str, str] = {}  # chamada -> rótulo da série

    header: _Header | None = None
    pending: tuple[str, date, str, SourceRef] | None = None
    line_numbers: dict[int, int] = {}

    lines = list(pdf.iter_lines(content))
    for position, line in enumerate(lines):
        number = line_numbers.get(line.page, 0) + 1
        line_numbers[line.page] = number
        origin = SourceRef(f"página {line.page}", number)

        months = [(month_column(word.text), _center(word)) for word in line.words]
        months = [(month, center) for month, center in months if month]
        if len(months) >= 3:
            header = _Header(months, _variation_columns(lines, position), line.page)
            pending = None
            continue

        footnote = _FOOTNOTE_TEXT.match(line.text)
        if footnote and not _BASE.search(line.text):
            footnotes[footnote.group(1)] = line.text[footnote.end():].strip()
            continue
        if header is None or header.page != line.page:
            continue

        base_match = _BASE.search(line.text)
        if base_match:
            label, mark = _label(line, base_match)
            base = date(int(base_match.group(2)), MONTHS[base_match.group(1).lower()], 1)
            if mark:
                marked[mark] = label
            numbers = _numbers(line, header)
            if not numbers:
                pending = (label, base, mark, origin)  # números na linha de baixo
                continue
        elif pending and line.words and all(parse_number(word.text) for word in line.words):
            label, base, mark, origin = pending
            numbers = _numbers(line, header)
        else:
            continue
        pending = None
        values.extend(_row(label, base, numbers, header, origin, issues))

    for mark, label in marked.items():
        note = footnotes.get(mark)
        if note:
            issues.append(ParseIssue.warning(f"nota sobre {label}: {note}", subject=normalize_label(label)))
    if not values:
        issues.append(ParseIssue.error("nenhum valor de índice encontrado no PDF", origin=SourceRef("página 1", 1)))
    return IndexReadResult(tuple(values), tuple(issues))


def _variation_columns(lines: list[pdf.Line], position: int) -> dict[str, float]:
    """Centros dos títulos das colunas de variação, nas linhas perto do cabeçalho de meses."""
    top, page = lines[position].top, lines[position].page
    found: dict[str, float] = {}
    for line in lines:
        if line.page != page or abs(line.top - top) > 15:
            continue
        for word in line.words:
            kind = _VARIATION_WORDS.get(word.text.lower())
            if kind and kind not in found:
                found[kind] = _center(word)
    return found


def _label(line: pdf.Line, base_match: re.Match) -> tuple[str, str]:
    """Rótulo à esquerda da base, sem a chamada de rodapé."""
    prefix = line.text[: base_match.start()].strip()
    mark = ""
    footnote = _FOOTNOTE_MARK.match(prefix)
    if footnote and not prefix.endswith(")"):
        prefix, mark = footnote.group(1), footnote.group(2)
    return re.sub(r"\s+", " ", prefix).strip(), mark


def _numbers(line: pdf.Line, header: _Header) -> list[pdf.Word]:
    """Palavras numéricas na área dos meses e das variações (exclui o "100" da base)."""
    first = header.months[0][1]
    return [
        word
        for word in line.words
        if parse_number(word.text) is not None and _center(word) > first - 0.6 * header.step
    ]


def _row(label, base, numbers, header, origin, issues) -> list[IndexValue]:
    last_month_center = header.months[-1][1]
    by_month: dict[date, Decimal] = {}
    variations: dict[str, Decimal] = {}
    key = normalize_label(label)
    for word in numbers:
        value, dot_decimal = parse_number(word.text)
        center = _center(word)
        if center > last_month_center + 0.6 * header.step:
            if header.variations:
                kind = min(header.variations, key=lambda k: abs(header.variations[k] - center))
                variations[kind] = value
            continue
        month = min(header.months, key=lambda m: abs(m[1] - center))[0]
        if month in by_month:
            issues.append(
                ParseIssue.error(f"{label}: dois valores para {month:%m/%Y}", origin=origin, subject=key)
            )
            continue
        if dot_decimal:
            issues.append(
                ParseIssue.warning(
                    f"{label} {month:%m/%Y}: '{word.text}' com ponto decimal; lido como {value}",
                    origin=origin,
                    subject=key,
                )
            )
        by_month[month] = value

    _check_variation(label, key, by_month, variations, origin, issues)
    return [IndexValue(label, key, base, month, value, origin) for month, value in sorted(by_month.items())]


def _check_variation(label, key, by_month, variations, origin, issues) -> None:
    printed = variations.get("month")
    months = sorted(by_month)
    if printed is None or len(months) < 2:
        return
    last, previous = months[-1], months[-2]
    if (last.year * 12 + last.month) - (previous.year * 12 + previous.month) != 1 or not by_month[previous]:
        return
    computed = (by_month[last] / by_month[previous] - 1) * 100
    if abs(computed - printed) > VARIATION_TOLERANCE:
        issues.append(
            ParseIssue.error(
                f"{label}: variação no mês impressa {printed}% não confere com a calculada "
                f"{computed:.3f}% ({previous:%m/%Y} → {last:%m/%Y}); algum número pode estar na coluna errada",
                origin=origin,
                subject=key,
            )
        )
