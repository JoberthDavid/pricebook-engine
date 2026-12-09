"""
Parsers dos sintéticos do SICRO.

Reproduz `prepare_synthetic_dataframe` (core/usefuls/synthetic_validator.py):

1. a primeira linha que passa no detector do tipo abre os dados (as
   linhas antes dela, como o cabeçalho do DNIT, são ignoradas);
2. dali até o fim, toda linha é linha de dados;
3. código, descrição e unidade passam por `strip()`;
4. valores numéricos: "-" vale zero, o resto é convertido.

Diferenças em relação ao caminho antigo, só em arquivos defeituosos:
onde o caminho antigo parava com uma exceção do pandas (ou gravava um
item sem código), aqui cada linha com problema vira um `ParseIssue` com
planilha e linha, e o arquivo inteiro é examinado.

Nesta fase: SI. MA, MO e EQ entram na fase 4, como subclasses de
`SicroSyntheticParser`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

from parsers.base import ParseContext
from parsers.readers import Row, get_reader
from parsers_sicro import layout
from structures.choices import Classification, FileType, ItemGroup, Methodology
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
# Base dos sintéticos
# ----------------------------------------------------------------------


class SicroSyntheticParser:
    methodology = Methodology.SICRO
    type_file: FileType
    description: str  # usado nas mensagens ("composição", "material"…)

    def is_data_row(self, cells: tuple[object, ...]) -> bool:
        raise NotImplementedError

    def read_row(self, row: Row, origin: SourceRef, builder: ResultBuilder) -> None:
        raise NotImplementedError

    # ------------------------------------------------------------------

    def parse(self, content: bytes, context: ParseContext) -> ParseResult:
        reader = get_reader(context.reader)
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
                f"nenhuma linha de dados de {self.description} foi encontrada na planilha {sheet!r}",
                origin=SourceRef(sheet, 1),
            )

        self._check_duplicates(builder.items, builder)
        return builder.build()

    # ------------------------------------------------------------------
    # Auxiliares para as subclasses
    # ------------------------------------------------------------------

    @staticmethod
    def read_code(value: object, pattern: str, origin: SourceRef, builder: ResultBuilder) -> str | None:
        try:
            code = normalize_code(value)
        except InvalidCode as error:
            builder.error(str(error), origin=origin, column="código")
            return None
        if code is None or re.fullmatch(pattern, code) is None:
            builder.error(f"código inválido: {value!r}", origin=origin, column="código")
            return None
        return code

    @staticmethod
    def read_text(value: object, field: str, origin: SourceRef, builder: ResultBuilder) -> str | None:
        result = text(value)
        if result is None:
            builder.error(f"{field} vazia", origin=origin, column=field)
        return result

    @staticmethod
    def read_value(value: object, field: str, origin: SourceRef, builder: ResultBuilder) -> Decimal | None:
        try:
            return to_decimal(value, field=field, origin=origin, dash_as_zero=True)
        except InvalidValue as error:
            builder.issues.append(error.issue)
            return None

    @staticmethod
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


# ----------------------------------------------------------------------
# SI: sintético de composições
# ----------------------------------------------------------------------


class SicroCompositionsParser(SicroSyntheticParser):
    """
    Uma linha por composição: código de 7 dígitos, descrição, unidade e
    custo unitário. Gera um `ItemRecord` e um `MonetaryValueRecord`
    (grupo CO, classificação PC), como o `MonetaryValuePreparer` faz hoje.
    """

    type_file = FileType.SINTETICO
    description = "composição"

    def is_data_row(self, cells: tuple[object, ...]) -> bool:
        # is_si_data_row do caminho antigo
        return (
            matches_pattern(cell(cells, layout.SI_CODE), layout.COMPOSITION_CODE)
            and is_text(cell(cells, layout.SI_DESCRIPTION))
            and is_text(cell(cells, layout.SI_UNIT))
            and is_numeric(cell(cells, layout.SI_VALUE))
        )

    def read_row(self, row: Row, origin: SourceRef, builder: ResultBuilder) -> None:
        cells = row.cells
        errors_before = len(builder.issues)

        code = self.read_code(cell(cells, layout.SI_CODE), layout.COMPOSITION_CODE, origin, builder)
        if code is None:
            return  # sem código, os demais campos não dizem nada útil
        description = self.read_text(cell(cells, layout.SI_DESCRIPTION), "descrição", origin, builder)
        unit = self.read_text(cell(cells, layout.SI_UNIT), "unidade", origin, builder)
        value = self.read_value(cell(cells, layout.SI_VALUE), "custo unitário", origin, builder)

        if len(builder.issues) > errors_before:
            return

        builder.items.append(ItemRecord(code, description, unit, origin))
        builder.monetary_values.append(
            MonetaryValueRecord(
                code=code,
                unit=unit,
                value=value,
                group=str(ItemGroup.COMPOSICAO),
                classification=str(Classification.PRECO),
                origin=origin,
            )
        )
