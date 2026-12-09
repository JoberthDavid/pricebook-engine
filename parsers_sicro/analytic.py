"""
Parser do analítico do SICRO (AN): uma passada, com máquina de estados.

Cada composição ocupa um bloco de linhas:

    SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO ...  FIC (col. 7)
    Custo Unitário de Referência ...      produção (col. 7), unidade (col. 8)
    0307731 | descrição ...               "Valores em reais (R$)" (col. 7)
    A - EQUIPAMENTOS / B - MÃO DE OBRA / C - MATERIAL / D - ATIVIDADES
    AUXILIARES / E - TEMPO FIXO / F - MOMENTO DE TRANSPORTE ...

O caminho antigo (BasicDataCompositionPreparer e AllocationPreparer em
core/usefuls/processing_file.py, removido na fase 7) lia o arquivo duas
vezes: na primeira, guardava FIC, produção/unidade e código em listas
separadas e as juntava pela posição; na segunda, distribuía os insumos
pela composição aberta.

Aqui:

- FIC, produção e unidade são associados à composição do próprio bloco.
  Se um bloco não tiver exatamente uma linha de título e uma de custo
  unitário antes da linha "Valores em reais (R$)", é erro (D4): o
  caminho antigo, nesse caso, passaria FIC e produção para a composição
  errada sem avisar. Em arquivo bem formado, o resultado é o mesmo.
- As regras de insumo são as do AllocationPreparer, na mesma ordem e com
  as mesmas condições (re.match sobre str(célula), checagem de tipo
  texto), aplicadas a todas as linhas que não abrem composição.
- Como no pandas: a primeira linha não vazia é descartada (era o
  cabeçalho do read_excel) e a coluna de produção vazia vale 0 (fillna),
  o que vale para FIC e produção.

Não grava nada nem consulta o banco. Códigos inexistentes na data-base
são verificados na ingestão.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from parsers import formats
from parsers.base import ParseContext
from parsers.readers import get_reader
from parsers_sicro import layout
from parsers_sicro.synthetic import cell, text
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
from structures.codes import InvalidCode, composition_group, normalize_code
from structures.graph import CompositionGraph
from structures.money import InvalidValue, to_decimal
from structures.records import CompositionRecord, InputRecord, SourceRef
from structures.result import ParseResult, ResultBuilder

_EQUIPMENT = re.compile(r"[EA]\d{4}")
_WORKMAN = re.compile(r"[P]\d{4}")
_MATERIAL = re.compile(r"[M]\d{4}")
_SEVEN_DIGITS = re.compile(r"\d{7}")

ZERO = Decimal(0)


def _match(pattern: re.Pattern[str], value: object) -> bool:
    """`re.match(padrão, str(célula))`, como no caminho antigo."""
    return pattern.match(str(value)) is not None


@dataclass
class _Block:
    """Linhas de título e de custo unitário vistas desde a última composição."""

    banners: list[tuple[SourceRef, object]] = field(default_factory=list)
    unit_costs: list[tuple[SourceRef, object, object]] = field(default_factory=list)


@dataclass
class _OpenComposition:
    code: str
    description: str | None
    unit: str | None
    production: Decimal | None
    fic: Decimal | None
    origin: SourceRef
    valid: bool
    inputs: list[InputRecord] = field(default_factory=list)


class SicroAnalyticParser:
    methodology = Methodology.SICRO
    type_file = FileType.ANALITICO
    file_format = formats.XLSX

    def parse(self, content: bytes, context: ParseContext) -> ParseResult:
        reader = get_reader()
        sheet = context.sheet_name or reader.sheet_names(content)[0]
        builder = ResultBuilder(str(self.methodology), str(self.type_file))

        block = _Block()
        current: _OpenComposition | None = None
        header_skipped = False
        inputs_without_composition = 0

        for row in reader.iter_rows(content, sheet):
            if not row.cells:
                continue
            if not header_skipped:
                header_skipped = True  # cabeçalho do read_excel antigo
                continue
            origin = SourceRef(sheet, row.number)
            cells = row.cells
            first = cell(cells, layout.AN_CODE)

            # ---- linhas que descrevem a composição (primeira passada antiga)
            if first == layout.AN_BANNER:
                block.banners.append((origin, cell(cells, layout.AN_PRODUCTION)))
            elif first == layout.AN_UNIT_COST:
                block.unit_costs.append(
                    (origin, cell(cells, layout.AN_PRODUCTION), cell(cells, layout.AN_UNIT))
                )
            elif cell(cells, layout.AN_PRODUCTION) == layout.AN_VALUES:
                self._close(current, builder)
                current = self._open(cells, origin, block, builder)
                block = _Block()
                continue

            # ---- insumos (segunda passada antiga): todas as linhas que não
            # abrem composição passam pelas regras, como no AllocationPreparer.
            records = self._inputs(cells, origin, builder)
            if not records:
                continue
            if current is None:
                inputs_without_composition += 1
                if inputs_without_composition == 1:
                    builder.error("insumo antes da primeira composição", origin=origin)
                continue
            current.inputs.extend(records)

        self._close(current, builder)

        if block.banners or block.unit_costs:
            where = (block.banners or block.unit_costs)[0][0]
            builder.warning("título de composição no fim do arquivo, sem a linha de código; ignorado", origin=where)
        if not builder.compositions and not any(issue.is_error for issue in builder.issues):
            builder.error(f"nenhuma composição encontrada na planilha {sheet!r}", origin=SourceRef(sheet, 1))

        for code, count in CompositionGraph(builder.compositions).duplicates().items():
            builder.warning(f"composição {code} aparece {count} vezes no arquivo")

        return builder.build()

    # ------------------------------------------------------------------
    # Composição
    # ------------------------------------------------------------------

    @staticmethod
    def _open(cells, origin: SourceRef, block: _Block, builder: ResultBuilder) -> _OpenComposition:
        errors_before = len(builder.issues)
        raw_code = cell(cells, layout.AN_CODE)
        try:
            code = normalize_code(raw_code)
        except InvalidCode:
            code = None
        if code is None or not _SEVEN_DIGITS.fullmatch(code):
            builder.error(f"código de composição inválido: {raw_code!r}", origin=origin, column="código")
            code = str(raw_code)

        description = text(cell(cells, layout.AN_DESCRIPTION))
        if description is None:
            builder.error(f"composição {code}: descrição vazia", origin=origin, column="descrição")

        # D4: exatamente uma linha de título (FIC) e uma de custo unitário
        # (produção e unidade) no bloco.
        fic = production = unit = None
        if len(block.banners) != 1 or len(block.unit_costs) != 1:
            builder.error(
                f"composição {code}: o bloco tem {len(block.banners)} linha(s) "
                f"'{layout.AN_BANNER}' e {len(block.unit_costs)} linha(s) '{layout.AN_UNIT_COST}'; "
                "esperada uma de cada (FIC, produção e unidade ficariam associados à composição errada)",
                origin=origin,
            )
        else:
            (banner_origin, fic_cell), (cost_origin, production_cell, unit_cell) = block.banners[0], block.unit_costs[0]
            fic = _value(fic_cell, "FIC", banner_origin, builder, empty_as_zero=True)
            production = _value(production_cell, "produção", cost_origin, builder, empty_as_zero=True)
            unit = text(unit_cell)
            if unit is None:
                builder.error(f"composição {code}: unidade vazia", origin=cost_origin, column="unidade")

        return _OpenComposition(
            code=code,
            description=description,
            unit=unit,
            production=production,
            fic=fic,
            origin=origin,
            valid=len(builder.issues) == errors_before,
        )

    @staticmethod
    def _close(current: _OpenComposition | None, builder: ResultBuilder) -> None:
        if current is None or not current.valid:
            return
        builder.compositions.append(
            CompositionRecord(
                code=current.code,
                description=current.description,
                unit=current.unit,
                production=current.production,
                fic=current.fic,
                group=composition_group(current.code),
                inputs=tuple(current.inputs),
                origin=current.origin,
            )
        )

    # ------------------------------------------------------------------
    # Insumos: regras do AllocationPreparer, na mesma ordem
    # ------------------------------------------------------------------

    def _inputs(self, cells, origin: SourceRef, builder: ResultBuilder) -> list[InputRecord]:
        code = cell(cells, layout.AN_CODE)
        quantity = cell(cells, layout.AN_QUANTITY)
        productive_use = cell(cells, layout.AN_PRODUCTIVE_USE)
        unproductive_use = cell(cells, layout.AN_UNPRODUCTIVE_USE)
        productive_cost = cell(cells, layout.AN_PRODUCTIVE_COST)
        unproductive_cost = cell(cells, layout.AN_UNPRODUCTIVE_COST)
        production = cell(cells, layout.AN_PRODUCTION)
        description = text(cell(cells, layout.AN_DESCRIPTION))
        unit_is_text = isinstance(productive_use, str)
        make = _InputFactory(origin, builder, description)

        if _match(_EQUIPMENT, code):
            return make.one(EQUIPAMENTO, code, quantity, layout.AN_EQUIPMENT_UNIT, use=productive_use)
        if _match(_WORKMAN, code):
            return make.one(MAODEOBRA, code, quantity, productive_use)
        if (
            _match(_MATERIAL, code)
            and unit_is_text
            and not _match(_SEVEN_DIGITS, unproductive_use)
            and not _match(_SEVEN_DIGITS, production)
        ):
            return make.one(MATERIAL, code, quantity, productive_use)
        if (
            _match(_SEVEN_DIGITS, code)
            and unit_is_text
            and not _match(_SEVEN_DIGITS, unproductive_use)
            and not _match(_SEVEN_DIGITS, production)
        ):
            return make.one(AUXILIAR, code, quantity, productive_use)
        if _match(_SEVEN_DIGITS, quantity):
            # Tempo fixo: a coluna de quantidade traz o código da composição
            # de transporte; quantidade e unidade vêm uma coluna à direita.
            return make.one(TEMPO_FIXO, quantity, productive_use, unproductive_use, proprietary=code)
        if (
            _match(_SEVEN_DIGITS, unproductive_use)
            and _match(_SEVEN_DIGITS, productive_cost)
            and _match(_SEVEN_DIGITS, unproductive_cost)
        ):
            # Momento de transporte: leito natural, revestimento primário e pavimentado.
            return (
                make.one(LEITO_NATURAL, unproductive_use, quantity, productive_use, proprietary=code)
                + make.one(REVESTIMENTO_PRIMARIO, productive_cost, quantity, productive_use, proprietary=code)
                + make.one(PAVIMENTADO, unproductive_cost, quantity, productive_use, proprietary=code)
            )
        if _match(_SEVEN_DIGITS, production) and unit_is_text:
            # Transporte ferroviário
            return make.one(FERROVIARIO, production, quantity, productive_use, proprietary=code)
        return []


@dataclass
class _InputFactory:
    origin: SourceRef
    builder: ResultBuilder
    description: str | None

    def one(self, kind, code, quantity, unit, *, use=None, proprietary=None) -> list[InputRecord]:
        errors_before = len(self.builder.issues)
        code_text = self._code(code, "código")
        proprietary_text = self._code(proprietary, "item transportado") if proprietary is not None else None
        quantity_value = _value(quantity, "quantidade", self.origin, self.builder)
        use_value = _value(use, "utilização", self.origin, self.builder) if kind == EQUIPAMENTO else None
        unit_text = text(unit)
        if unit_text is None:
            self.builder.error("unidade do insumo vazia", origin=self.origin, column="unidade")
        if len(self.builder.issues) > errors_before:
            return []
        return [
            InputRecord(
                kind=kind,
                code=code_text,
                quantity=quantity_value,
                unit=unit_text,
                use=use_value,
                proprietary_code=proprietary_text,
                description=self.description,
                origin=self.origin,
            )
        ]

    def _code(self, value, field_name: str) -> str | None:
        try:
            code = normalize_code(value)
        except InvalidCode as error:
            self.builder.error(str(error), origin=self.origin, column=field_name)
            return None
        if code is None:
            self.builder.error(f"{field_name} vazio", origin=self.origin, column=field_name)
        return code


def _value(value, field_name: str, origin: SourceRef, builder: ResultBuilder, *, empty_as_zero: bool = False):
    try:
        result = to_decimal(value, field=field_name, origin=origin, allow_empty=empty_as_zero)
    except InvalidValue as error:
        builder.issues.append(error.issue)
        return None
    return ZERO if result is None else result

