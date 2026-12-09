"""
Parsers dos sintéticos do SICRO.

Reproduz `prepare_synthetic_dataframe`, do caminho antigo com pandas
(core/usefuls/synthetic_validator.py, removido na fase 7):

1. a primeira linha que passa no detector do tipo abre os dados (as
   linhas antes dela, como o cabeçalho do DNIT, são ignoradas);
2. dali até o fim, toda linha é linha de dados;
3. código, descrição e unidade passam por `strip()`;
4. valores numéricos: "-" vale zero, o resto é convertido.

Diferenças em relação ao caminho antigo, só em arquivos defeituosos:
onde o caminho antigo parava com uma exceção do pandas (ou gravava um
item sem código), aqui cada linha com problema vira um `ParseIssue` com
planilha e linha, e o arquivo inteiro é examinado.

Os quatro tipos (SI, MA, MO, EQ) compartilham o mesmo parser. O que
muda entre eles está em `layout.py`: padrão do código, colunas
numéricas, unidade e quais colunas viram valor monetário.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

from parsers import formats
from parsers.base import ParseContext
from parsers.readers import Row, get_reader
from parsers_sicro import layout
from structures.choices import FileType, Methodology
from structures.codes import InvalidCode, normalize_code
from structures.money import InvalidValue, to_decimal
from structures.records import ItemRecord, MonetaryValueRecord, SourceRef
from structures.result import ParseResult, ResultBuilder

# ----------------------------------------------------------------------
# Predicados de célula: cópia, célula a célula, das funções do caminho
# antigo (is_text, is_numeric, is_numeric_or_dash, matches_pattern).
# ----------------------------------------------------------------------


def cell(cells: tuple[object, ...], index: int) -> object:
    return cells[index] if index < len(cells) else None


def is_text(value: object) -> bool:
    return value is not None and bool(str(value).strip())


def is_numeric(value: object) -> bool:
    if value is None:
        return False
    try:
        Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        return False
    return True


def is_numeric_or_dash(value: object) -> bool:
    if value is None:
        return False
    if str(value).strip() == layout.DASH:
        return True
    return is_numeric(value)


def matches_pattern(value: object, pattern: str) -> bool:
    return value is not None and re.fullmatch(pattern, str(value).strip()) is not None


def text(value: object) -> str | None:
    """Texto da célula com `strip()`, ou `None` se vazia."""
    if value is None:
        return None
    stripped = str(value).strip()
    return stripped or None


# ----------------------------------------------------------------------
# Parser dos sintéticos
# ----------------------------------------------------------------------


class SicroSyntheticParser:
    methodology = Methodology.SICRO
    file_format = formats.XLSX
    layout: layout.SyntheticLayout

    @property
    def type_file(self) -> FileType:
        return self.layout.type_file

    # ------------------------------------------------------------------
    # Detector da primeira linha de dados (ROW_VALIDATORS do caminho antigo)
    # ------------------------------------------------------------------

    def is_data_row(self, cells: tuple[object, ...]) -> bool:
        spec = self.layout
        if not matches_pattern(cell(cells, spec.code_column), spec.code_pattern):
            return False
        if not is_text(cell(cells, spec.description_column)):
            return False
        if spec.unit_column is not None and not is_text(cell(cells, spec.unit_column)):
            return False
        for number in spec.numbers:
            check = is_numeric if number.detect == layout.NUMERIC else is_numeric_or_dash
            if not check(cell(cells, number.index)):
                return False
        return True

    # ------------------------------------------------------------------

    def parse(self, content: bytes, context: ParseContext) -> ParseResult:
        reader = get_reader()
        sheet = context.sheet_name or reader.sheet_names(content)[0]
        builder = ResultBuilder(str(self.methodology), str(self.type_file))

        started = False
        for row in reader.iter_rows(content, sheet):
            if not started:
                if not self.is_data_row(row.cells):
                    continue
                started = True
            origin = SourceRef(sheet, row.number)
            if not row.cells:
                builder.error("linha vazia no meio dos dados", origin=origin)
                continue
            self.read_row(row, origin, builder)

        if not started:
            builder.error(
                f"nenhuma linha de dados de {self.layout.noun} foi encontrada na planilha {sheet!r}",
                origin=SourceRef(sheet, 1),
            )

        _check_duplicates(builder.items, builder)
        return builder.build()

    def read_row(self, row: Row, origin: SourceRef, builder: ResultBuilder) -> None:
        spec = self.layout
        cells = row.cells
        errors_before = len(builder.issues)

        code = _read_code(cell(cells, spec.code_column), spec.code_pattern, origin, builder)
        if code is None:
            return  # sem código, os demais campos não dizem nada útil
        description = _read_text(cell(cells, spec.description_column), "descrição", origin, builder)
        if spec.unit_column is None:
            unit = spec.fixed_unit
        else:
            unit = _read_text(cell(cells, spec.unit_column), "unidade", origin, builder)
        # Todas as colunas numéricas são conferidas, como o to_numeric do
        # caminho antigo. Célula vazia só é aceita nas que não viram
        # registro (o caminho antigo as transforma em NaN e não as usa; no
        # EQ de DF 07/2023, 49 equipamentos têm essas colunas vazias).
        recorded = {index for index, _ in spec.monetary}
        values = {
            number.index: _read_value(
                cell(cells, number.index), number.field, origin, builder, allow_empty=number.index not in recorded
            )
            for number in spec.numbers
        }

        if len(builder.issues) > errors_before:
            builder.attribute(errors_before, code)
            return

        builder.items.append(ItemRecord(code, description, unit, origin))
        for index, classification in spec.monetary:
            builder.monetary_values.append(
                MonetaryValueRecord(
                    code=code,
                    unit=unit,
                    value=values[index],
                    group=str(spec.group),
                    classification=str(classification),
                    origin=origin,
                )
            )


class SicroCompositionsParser(SicroSyntheticParser):
    """SI: um preço (PC) por composição."""

    layout = layout.SI


class SicroMaterialsParser(SicroSyntheticParser):
    """MA: um custo (CT) por material."""

    layout = layout.MA


class SicroWorkmenParser(SicroSyntheticParser):
    """MO: um custo (CT) por categoria, da coluna "Custo (R$)"."""

    layout = layout.MO


class SicroEquipmentParser(SicroSyntheticParser):
    """EQ: custo produtivo (PR) e improdutivo (IM); unidade sempre "h"."""

    layout = layout.EQ


# ----------------------------------------------------------------------
# Auxiliares
# ----------------------------------------------------------------------


def _read_code(value: object, pattern: str, origin: SourceRef, builder: ResultBuilder) -> str | None:
    try:
        code = normalize_code(value)
    except InvalidCode as error:
        builder.error(str(error), origin=origin, column="código")
        return None
    if code is None or re.fullmatch(pattern, code) is None:
        builder.error(f"código inválido: {value!r}", origin=origin, column="código")
        return None
    return code


def _read_text(value: object, field: str, origin: SourceRef, builder: ResultBuilder) -> str | None:
    result = text(value)
    if result is None:
        builder.error(f"{field} vazia", origin=origin, column=field)
    return result


def _read_value(
    value: object, field: str, origin: SourceRef, builder: ResultBuilder, *, allow_empty: bool = False
) -> Decimal | None:
    try:
        return to_decimal(value, field=field, origin=origin, dash_as_zero=True, allow_empty=allow_empty)
    except InvalidValue as error:
        builder.issues.append(error.issue)
        return None


def _check_duplicates(items: Iterable[ItemRecord], builder: ResultBuilder) -> None:
    """
    Código repetido vira aviso, não erro: o caminho antigo aceita (as
    linhas repetidas são ignoradas na gravação, por `ignore_conflicts`).
    O EQ de DF 07/2023 tem 14 códigos em linhas duplicadas.
    """
    first: dict[str, ItemRecord] = {}
    for item in items:
        previous = first.setdefault(item.code, item)
        if previous is item:
            continue
        same = (previous.description, previous.unit) == (item.description, item.unit)
        detail = "linha idêntica" if same else "com descrição ou unidade diferente"
        builder.warning(
            f"código {item.code} repetido ({detail}; primeira ocorrência na linha {previous.origin.row})",
            origin=item.origin,
            column="código",
        )
