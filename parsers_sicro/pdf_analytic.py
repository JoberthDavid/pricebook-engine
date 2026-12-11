"""
Analítico do SICRO em PDF (AN), anos em que o DNIT só publicou PDF.

Em DF 01/2017 cada composição é um bloco, quase sempre numa página só:

    SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO  Distrito Federal  [FIC 0,00803]
    Custo Unitário de Referência  Janeiro/2017  Produção da equipe 5,00 m³
    2003868 Lastro de pedra de mão ...                Valores em reais (R$)
    A - EQUIPAMENTOS        Quantidade | Utilização Operativa | Improdutiva | ...
    B - MÃO DE OBRA         Quantidade | Unidade | ...
    C - MATERIAL            Quantidade | Unidade | ...
    D - ATIVIDADES AUXILIARES  Quantidade | Unidade | ...
    E - TEMPO FIXO          Código | Quantidade | Unidade | ...
    F - MOMENTO DE TRANSPORTE  Quantidade | Unidade | LN | RP | P   (ou "Ferrovia")

Gera os mesmos registros que o parser do xlsx (`CompositionRecord` com
`InputRecord`). Regras de leitura:

- O arquivo é lido como uma sequência de linhas, sem olhar a quebra de
  página: um bloco pode começar no pé de uma página e continuar na
  seguinte. Cada bloco começa na linha de título ("SISTEMA DE CUSTOS
  ..."); o cabeçalho de cada página ("DNIT CGCIT") é ignorado.
- O tipo do insumo vem da seção (A a F), não de padrões de código. O
  código de cada linha tem de ser do padrão da seção; se não for, é erro.
  A seção A nem sempre tem título: começa logo depois da composição.
- Colunas: cada palavra à direita da descrição vai para o título de
  coluna da seção cujo centro está mais perto do centro dela. Os títulos
  são lidos do próprio arquivo, então pequenos deslocamentos entre anos
  não quebram a leitura.
- Linhas da tabela: uma linha começa com o código à esquerda. Descrições
  longas quebram em várias linhas visuais, e o código (ou um valor) pode
  ficar centrado na altura delas. Cada linha visual sem código pertence
  à linha de código mais próxima na vertical, na mesma seção e na mesma
  página (empate: a de cima); no alto de uma página, à última linha da
  página anterior.
- Código de 6 dígitos onde vai um de 7 (o PDF perdeu o zero à esquerda)
  é completado com zero, com aviso.
- Linhas de total ("Custo ...", "Subtotal", "DMT") são ignoradas.
- FIC ausente no título vale 0, como a célula vazia no xlsx.

Composição com problema é pulada, e não recusa o arquivo: os erros dela
viram avisos "composição X ignorada: ...", e o resultado sai com
`skip_bad_compositions`, para a ingestão fazer o mesmo com o que não
existir na data-base. Os PDFs publicados têm defeitos que não dá para
corrigir na leitura (quantidade em branco, por exemplo; veja a seção 14
de docs/arquitetura-parser.md). Problema fora de uma composição (linha
antes do primeiro título, nenhuma composição) continua sendo erro.

Os custos impressos não são lidos: o composition-engine recalcula e
confere os custos das composições ingeridas.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal

from parsers import formats
from parsers.base import ParseContext
from parsers.readers import pdf
from parsers_sicro import layout
from parsers_sicro.synthetic import _read_value
from structures.choices import (
    AUXILIAR,
    EQUIPAMENTO,
    FERROVIARIO,
    LEITO_NATURAL,
    MAODEOBRA,
    MATERIAL,
    PAVIMENTADO,
    REVESTIMENTO_PRIMARIO,
    TEMPO_FIXO,
    FileType,
    Methodology,
)
from structures.codes import composition_group
from structures.graph import CompositionGraph
from structures.records import CompositionRecord, InputRecord, SourceRef
from structures.result import ParseIssue, ParseResult, ResultBuilder

CODE_LIMIT = 45  # o código da linha começa à esquerda deste x
VALUES_START = 245  # à direita deste x ficam as colunas de valores
TITLES_START = 200  # títulos de coluna na linha do título da seção (alguns começam em 243)
TOTALS_START = 340  # linhas de total começam à direita deste x
TOTAL_WORDS = frozenset({"Custo", "Subtotal", "DMT"})
PAGE_HEADER = "DNIT"  # primeira palavra do cabeçalho de página ("DNIT CGCIT", às vezes "DNIT DNIT")
ZERO = Decimal(0)

_COMPOSITION = re.compile(r"\d{7}")
_ITEM = re.compile(r"[A-Z]\d{4}|\d{7}")
_ROW_CODE = re.compile(r"[A-Z]\d{4}|\d{6,7}")  # 6 dígitos: zero à esquerda perdido no PDF
_HAS_DIGIT = re.compile(r"\d")


@dataclass(frozen=True)
class _Section:
    letter: str
    noun: str
    code: re.Pattern[str]


SECTIONS = {
    "A": _Section("A", "equipamento", re.compile(r"[EA]\d{4}")),
    "B": _Section("B", "mão de obra", re.compile(r"P\d{4}")),
    "C": _Section("C", "material", re.compile(r"M\d{4}")),
    "D": _Section("D", "atividade auxiliar", _COMPOSITION),
    "E": _Section("E", "tempo fixo", _ITEM),
    "F": _Section("F", "momento de transporte", _ITEM),
}
READ_COLUMNS = frozenset({"Quantidade", "Unidade", "Operativa", "Código", "LN", "RP", "P", "Ferrovia"})
_ROAD = ((LEITO_NATURAL, "LN"), (REVESTIMENTO_PRIMARIO, "RP"), (PAVIMENTADO, "P"))


@dataclass(frozen=True)
class _Line:
    """Uma linha do PDF com o número dela na página (para a origem)."""

    line: pdf.Line
    number: int

    @property
    def words(self) -> tuple[pdf.Word, ...]:
        return self.line.words

    @property
    def text(self) -> str:
        return self.line.text

    @property
    def origin(self) -> SourceRef:
        return SourceRef(f"página {self.line.page}", self.number)


@dataclass
class _Row:
    code: str
    first: _Line
    parts: list[_Line] = field(default_factory=list)


@dataclass
class _SectionRows:
    section: _Section
    headers: list[pdf.Word] = field(default_factory=list)
    rows: list[_Row] = field(default_factory=list)
    loose: list[_Line] = field(default_factory=list)  # pedaços de linha sem código


class SicroAnalyticPdfParser:
    methodology = Methodology.SICRO
    type_file = FileType.ANALITICO
    file_format = formats.PDF

    def parse(self, content: bytes, context: ParseContext) -> ParseResult:
        builder = ResultBuilder(str(self.methodology), str(self.type_file), skip_bad_compositions=True)
        for block in _blocks(_lines(content), builder):
            errors_before = len(builder.issues)
            composition = _composition(block, builder, derive_quantity=context.derive_missing_quantity)
            if composition is not None:
                builder.compositions.append(composition)
            else:
                _skip(block, builder, errors_before)

        if not builder.compositions and not any(issue.is_error for issue in builder.issues):
            message = "nenhuma composição aproveitável no PDF" if builder.skipped else "nenhuma composição encontrada no PDF"
            builder.error(message, origin=SourceRef("página 1", 1))
        for code, count in CompositionGraph(builder.compositions).duplicates().items():
            builder.warning(f"composição {code} aparece {count} vezes no arquivo")
        return builder.build()


# ----------------------------------------------------------------------
# Linhas e blocos
# ----------------------------------------------------------------------


def _lines(content: bytes) -> Iterator[_Line]:
    for lines in pdf.iter_pages(content):
        for number, line in enumerate(lines, start=1):
            if number == 1 and line.words[0].text == PAGE_HEADER and len(line.words) <= 2:
                continue
            yield _Line(line, number)


def _blocks(lines: Iterator[_Line], builder: ResultBuilder) -> Iterator[list[_Line]]:
    """Blocos de linhas, cada um começando no título de uma composição."""
    block: list[_Line] = []
    for line in lines:
        if line.text.startswith(layout.AN_BANNER):
            if block:
                yield block
            block = [line]
        elif block:
            block.append(line)
        else:
            builder.error(f"linha antes do primeiro título de composição: {line.text!r}", origin=line.origin)
    if block:
        yield block


def _skip(block: list[_Line], builder: ResultBuilder, errors_before: int) -> None:
    """Os erros de uma composição pulada viram avisos, com o código dela."""
    code = block[2].words[0].text if len(block) > 2 and _is_composition_line(block[2]) else None
    label = f"composição {code} ignorada" if code else "bloco de composição ignorado"
    builder.skipped.append(code or "?")
    for position in range(errors_before, len(builder.issues)):
        issue = builder.issues[position]
        if issue.is_error:
            builder.issues[position] = ParseIssue.warning(
                f"{label}: {issue.message}", origin=issue.origin, column=issue.column, subject=code
            )


# ----------------------------------------------------------------------
# Composição
# ----------------------------------------------------------------------


def _composition(
    block: list[_Line], builder: ResultBuilder, *, derive_quantity: bool = False
) -> CompositionRecord | None:
    errors_before = len(builder.issues)
    banner = block[0]
    if len(block) < 3 or not block[1].text.startswith(layout.AN_UNIT_COST) or not _is_composition_line(block[2]):
        builder.error(
            f"composição sem a linha '{layout.AN_UNIT_COST}' e a do código, logo depois do título",
            origin=banner.origin,
        )
        return None
    unit_cost, opening = block[1], block[2]
    code = opening.words[0].text

    fic = _fic(banner, builder)
    production, unit = _production_and_unit(unit_cost, code, builder)

    limit = _values_x(opening)
    description_words = [w.text for w in opening.words[1:] if w.x0 < limit]
    body = 3
    while body < len(block) and _is_description_continuation(block[body]):
        description_words.extend(w.text for w in block[body].words)
        body += 1
    description = " ".join(description_words)
    if not description:
        builder.error(f"composição {code}: descrição vazia", origin=opening.origin, column="descrição")

    inputs: list[InputRecord] = []
    for section in _sections(block[body:], builder):
        inputs.extend(_inputs(section, code, builder, derive_quantity=derive_quantity))

    if any(issue.is_error for issue in builder.issues[errors_before:]):
        return None
    return CompositionRecord(
        code=code,
        description=description,
        unit=unit,
        production=production,
        fic=fic,
        group=composition_group(code),
        inputs=tuple(inputs),
        origin=opening.origin,
    )


def _is_composition_line(line: _Line) -> bool:
    first = line.words[0]
    return first.x0 < CODE_LIMIT and _COMPOSITION.fullmatch(first.text) is not None and layout.AN_VALUES in line.text


def _values_x(line: _Line) -> float:
    word = line.line.find("Valores")
    return word.x0 if word is not None else float("inf")


def _is_description_continuation(line: _Line) -> bool:
    """Linha de texto logo abaixo do código da composição, antes da tabela."""
    return CODE_LIMIT <= line.words[0].x0 < VALUES_START


def _fic(line: _Line, builder: ResultBuilder):
    words = [w.text for w in line.words]
    if "FIC" not in words:
        return ZERO  # sem FIC no título: 0, como a célula vazia no xlsx
    position = words.index("FIC")
    if position + 1 == len(words):
        builder.error("FIC sem valor", origin=line.origin, column="FIC")
        return None
    return _read_value(words[position + 1], "FIC", line.origin, builder)


def _production_and_unit(line: _Line, code: str, builder: ResultBuilder):
    words = [w.text for w in line.words]
    if len(words) < 3 or words[-3] != "equipe":
        builder.error(f"composição {code}: produção da equipe e unidade não encontradas", origin=line.origin)
        return None, None
    return _read_value(words[-2], "produção", line.origin, builder, allow_empty=True), words[-1]


# ----------------------------------------------------------------------
# Seções e linhas da tabela
# ----------------------------------------------------------------------


def _section_letter(line: _Line) -> str | None:
    words = line.words
    if len(words) >= 2 and words[0].x0 < 30 and words[0].text in SECTIONS and words[1].text == "-":
        return words[0].text
    return None


def _is_total(line: _Line) -> bool:
    first = line.words[0]
    return first.x0 >= TOTALS_START and first.text in TOTAL_WORDS


def _is_header(line: _Line) -> bool:
    """Títulos de coluna (sem dígitos), antes da primeira linha da seção."""
    return line.words[0].x0 >= TITLES_START and not any(_HAS_DIGIT.search(w.text) for w in line.words)


def _sections(lines: list[_Line], builder: ResultBuilder) -> list[_SectionRows]:
    sections = [_SectionRows(SECTIONS["A"])]  # o título da seção A às vezes falta
    for line in lines:
        current = sections[-1]
        letter = _section_letter(line)
        if letter is not None:
            if letter != "A" or current.rows or current.loose:
                current = _SectionRows(SECTIONS[letter])
                sections.append(current)
            current.headers.extend(w for w in line.words if w.x0 >= TITLES_START)
            continue
        if _is_total(line):
            continue
        first = line.words[0]
        if first.x0 < CODE_LIMIT and _ROW_CODE.fullmatch(first.text):
            current.rows.append(_Row(first.text, line, [line]))
        elif not current.rows and not current.loose and _is_header(line):
            current.headers.extend(line.words)  # títulos de coluna em mais de uma linha
        else:
            current.loose.append(line)
    for section in sections:
        if section.loose and not section.rows:
            line = section.loose[0]
            builder.error(f"linha sem código de insumo na seção {section.section.letter}: {line.text!r}", origin=line.origin)
            continue
        for line in section.loose:
            _nearest_row(section.rows, line).parts.append(line)
    return sections


def _nearest_row(rows: list[_Row], line: _Line) -> _Row:
    page = line.line.page
    same_page = [row for row in rows if row.first.line.page == page]
    if same_page:
        return min(same_page, key=lambda row: (abs(row.first.line.top - line.line.top), row.first.line.top > line.line.top))
    before = [row for row in rows if row.first.line.page < page]
    return before[-1] if before else rows[0]


def _center(word: pdf.Word) -> float:
    return (word.x0 + word.x1) / 2


def _columns(row: _Row, headers: list[pdf.Word], where: str, builder: ResultBuilder):
    """
    Palavras de valor por título de coluna, e a descrição da linha.

    Títulos de várias palavras ("Custo Unitário") contam como palavras
    separadas; só importa a palavra que identifica a coluna lida. Duas
    palavras na mesma coluna lida é erro; nas colunas de custo, que não
    são lidas, não importa.
    """
    parts = sorted(row.parts, key=lambda part: (part.line.page, part.line.top))
    code_word = row.first.words[0]
    words = [w for part in parts for w in part.words if w is not code_word]
    description = " ".join(w.text for w in words if w.x0 < VALUES_START)
    if not headers:
        builder.error(f"{where}: seção sem títulos de coluna", origin=row.first.origin)
        return None, description
    columns: dict[str, str] = {}
    for word in (w for w in words if w.x0 >= VALUES_START):
        header = min(headers, key=lambda h: abs(_center(h) - _center(word))).text
        if header not in READ_COLUMNS:
            continue
        if header in columns:
            builder.error(
                f"{where}: dois valores na coluna {header!r} ({columns[header]!r} e {word.text!r})",
                origin=row.first.origin,
            )
            return None, description
        columns[header] = word.text
    return columns, description


# ----------------------------------------------------------------------
# Insumos
# ----------------------------------------------------------------------


def _inputs(
    rows: _SectionRows, composition: str, builder: ResultBuilder, *, derive_quantity: bool = False
) -> list[InputRecord]:
    section = rows.section
    names = {h.text for h in rows.headers}
    records: list[InputRecord] = []

    for row in rows.rows:
        origin = row.first.origin
        code = _seven_digits(row.code, section, origin, builder)
        where = f"composição {composition}, {section.noun} {code}"
        if not section.code.fullmatch(code):
            builder.error(f"{where}: código fora do padrão da seção {section.letter}", origin=origin, column="código")
            continue
        columns, description = _columns(row, rows.headers, where, builder)
        if columns is None:
            continue

        def value(name: str, label: str, columns=columns, where=where, origin=origin):
            word = columns.get(name)
            if word is None:
                builder.error(f"{where}: coluna {label!r} vazia", origin=origin, column=label)
            return word

        def quantity(row=row, columns=columns, where=where, origin=origin):
            word = columns.get("Quantidade")
            if word is not None or not derive_quantity or section.letter == "A":
                return value("Quantidade", "quantidade")
            derived, detail = _quantity_from_cost(row, rows.headers)
            if derived is None:
                builder.error(
                    f"{where}: {QUANTITY_EMPTY}; tentativa de calcular pelo custo da linha falhou: {detail}",
                    origin=origin,
                    column="quantidade",
                )
                return None
            builder.warning(f"{where}: quantidade em branco, calculada pelo custo da linha: {detail}", origin=origin)
            return derived

        make = _Factory(where, origin, builder, description)
        letter = section.letter
        if letter == "A":
            records += make.one(EQUIPAMENTO, code, value("Quantidade", "quantidade"), layout.AN_EQUIPMENT_UNIT,
                                use=value("Operativa", "utilização operativa"))  # fmt: skip
        elif letter in "BCD":
            kind = {"B": MAODEOBRA, "C": MATERIAL, "D": AUXILIAR}[letter]
            records += make.one(kind, code, quantity(), value("Unidade", "unidade"))
        elif letter == "E":
            transport = value("Código", "código do transporte")
            records += make.one(TEMPO_FIXO, transport, quantity(), value("Unidade", "unidade"),
                                proprietary=code)  # fmt: skip
        elif "Ferrovia" in names:
            records += make.one(FERROVIARIO, value("Ferrovia", "código do transporte ferroviário"),
                                quantity(), value("Unidade", "unidade"), proprietary=code)  # fmt: skip
        else:
            moment, unit = quantity(), value("Unidade", "unidade")
            transports = [(kind, value(header, f"código do transporte {header}")) for kind, header in _ROAD]
            if all(transport is not None for _, transport in transports):
                for kind, transport in transports:
                    records += make.one(kind, transport, moment, unit, proprietary=code)
    return records


# ----------------------------------------------------------------------
# Quantidade em branco: custo total ÷ custo unitário da linha
# ----------------------------------------------------------------------

QUANTITY_EMPTY = "coluna 'quantidade' vazia"
QUANTITY_PLACES = Decimal("0.00001")  # as quantidades do SICRO têm 5 casas
COST_ROUNDING = Decimal("0.00005")  # metade da última casa dos custos impressos (4 casas)
_NUMBER = re.compile(r"\d{1,3}(?:\.\d{3})+,\d+|\d+,\d+|\d+")
MERGE_GAP = 1.5  # o PDF parte números em palavras coladas ("1" "8,7452" = 18,7452)


def _merged_numbers(words: list[pdf.Word]) -> list[tuple[float, str]]:
    """Palavras de uma linha, coladas quando quase encostam: [(x0, texto)]."""
    merged: list[list] = []
    for word in sorted(words, key=lambda w: w.x0):
        if merged and word.x0 - merged[-1][2] <= MERGE_GAP:
            merged[-1][1] += word.text
            merged[-1][2] = word.x1
        else:
            merged.append([word.x0, word.text, word.x1])
    return [(x0, text) for x0, text, _ in merged]


def _brazilian(text: str) -> Decimal | None:
    if not _NUMBER.fullmatch(text):
        return None
    return Decimal(text.replace(".", "").replace(",", "."))


def _quantity_from_cost(row: _Row, headers: list[pdf.Word]) -> tuple[str | None, str]:
    """
    A quantidade de uma linha sem ela, pelos custos impressos na mesma
    linha: custo total ÷ custo unitário (ou horário), com 5 casas, desde
    que ela reproduza o custo total. Devolve (quantidade no formato do PDF
    ou None, explicação).
    """
    cost_titles = [h for h in headers if h.text in ("Custo", "Preço")]
    if not cost_titles:
        return None, "a seção não tem colunas de custo"
    start = min(h.x0 for h in cost_titles) - 25
    code_word = row.first.words[0]
    numbers: list[tuple[float, str]] = []
    for part in row.parts:
        words = [w for w in part.words if w is not code_word and w.x0 >= start]
        numbers += [(x0, text) for x0, text in _merged_numbers(words) if _brazilian(text) is not None]
    numbers.sort()
    if len(numbers) != 2:
        found = ", ".join(text for _, text in numbers) or "nenhum"
        return None, f"esperados custo unitário e custo total na linha; encontrados: {found}"
    (_, unit_text), (_, total_text) = numbers
    unit_cost, total = _brazilian(unit_text), _brazilian(total_text)
    if unit_cost == 0:
        return None, f"custo unitário zero (custo total {total_text})"
    quantity = (total / unit_cost).quantize(QUANTITY_PLACES)
    if quantity <= 0:
        return None, f"quantidade calculada {quantity} (custo total {total_text} ÷ custo unitário {unit_text})"
    tolerance = COST_ROUNDING + unit_cost * QUANTITY_PLACES / 2
    if abs(quantity * unit_cost - total) > tolerance:
        return None, (
            f"{quantity} × custo unitário {unit_text} não reproduz o custo total {total_text}"
        )
    text = f"{quantity:.5f}".replace(".", ",")
    return text, f"custo total {total_text} ÷ custo unitário {unit_text} = {text}"


def _seven_digits(code: str, section: _Section, origin: SourceRef, builder: ResultBuilder) -> str:
    if len(code) == 6 and code.isdigit():
        builder.warning(
            f"código {code} com 6 dígitos na seção {section.letter}; lido como {code.zfill(7)}",
            origin=origin,
            column="código",
        )
        return code.zfill(7)
    return code


@dataclass
class _Factory:
    where: str
    origin: SourceRef
    builder: ResultBuilder
    description: str

    def one(self, kind, code, quantity, unit, *, use=None, proprietary=None) -> list[InputRecord]:
        if code is None or quantity is None or unit is None or (kind == EQUIPAMENTO and use is None):
            return []  # o erro já foi registrado
        errors_before = len(self.builder.issues)
        if not _ITEM.fullmatch(code):
            self.builder.error(f"{self.where}: código {code!r} inválido", origin=self.origin, column="código")
        quantity_value = _read_value(quantity, "quantidade", self.origin, self.builder)
        use_value = _read_value(use, "utilização", self.origin, self.builder) if kind == EQUIPAMENTO else None
        if len(self.builder.issues) > errors_before:
            return []
        return [
            InputRecord(
                kind=kind,
                code=code,
                quantity=quantity_value,
                unit=unit,
                use=use_value,
                proprietary_code=proprietary,
                description=self.description or None,
                origin=self.origin,
            )
        ]
