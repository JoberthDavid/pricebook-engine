"""
Sintéticos do SICRO em PDF (anos em que o DNIT só publicou PDF).

Mesmo conteúdo do xlsx, com outra disposição. Em DF 01/2017:

    SI  Código | Descrição do Serviço                     | Unidade | Custo Unitário (R$)
    MA  Código | Descrição                                | Unidade | Preço Unitário (R$)
    MO  Código | Descrição | Unidade | Salário | Encargos Totais (%) | Custo (R$)
    EQ  Código | Descrição | Custo Horário Produtivo | Custo Horário Improdutivo

Regras de leitura:

- uma linha de dados começa com o código (padrão do tipo) à esquerda e
  termina com os valores da tabela, na ordem das colunas;
- a unidade é a palavra antes dos valores, se estiver na faixa da coluna
  "Unidade" (cerca de 20 pt antes do título da coluna);
- descrições longas continuam nas linhas de baixo, só com texto na faixa
  da descrição; elas são juntadas com espaço, como no xlsx;
- cabeçalho (antes da primeira linha de dados da página) e número da
  página (rodapé) são ignorados;
- valores no formato brasileiro ("15.050,4342"); "-" vale zero, como no
  xlsx. Os encargos da mão de obra vêm em percentual e não são gravados.

Gera os mesmos registros que o parser do xlsx (`ItemRecord` e
`MonetaryValueRecord`), com origem "página N", linha N da página.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from parsers import formats
from parsers.base import ParseContext
from parsers.readers import pdf
from parsers_sicro import layout
from parsers_sicro.synthetic import _check_duplicates, _read_value
from structures.choices import Classification, FileType, ItemGroup, Methodology
from structures.records import ItemRecord, MonetaryValueRecord, SourceRef
from structures.result import ParseResult, ResultBuilder

UNIT_MARGIN = 25  # pt antes do título "Unidade" em que a unidade pode começar
CODE_LIMIT = 50  # o código fica à esquerda deste x


@dataclass(frozen=True)
class PdfSyntheticLayout:
    type_file: FileType
    group: ItemGroup
    noun: str
    code_pattern: str
    values: tuple[str, ...]  # nomes das colunas numéricas, da esquerda para a direita
    monetary: tuple[tuple[int, Classification], ...]  # (índice em values, classificação)
    has_unit: bool = True
    fixed_unit: str | None = None
    percent: frozenset[int] = frozenset()  # índices em values que vêm em %


SI = PdfSyntheticLayout(
    FileType.SINTETICO, ItemGroup.COMPOSICAO, "composição", layout.COMPOSITION_CODE,
    ("custo unitário",), ((0, Classification.PRECO),),
)  # fmt: skip
MA = PdfSyntheticLayout(
    FileType.MATERIAL, ItemGroup.MATERIAL, "material", layout.MATERIAL_CODE,
    ("preço unitário",), ((0, Classification.CUSTO),),
)  # fmt: skip
MO = PdfSyntheticLayout(
    FileType.MAODEOBRA, ItemGroup.MAODEOBRA, "mão de obra", layout.WORKMAN_CODE,
    ("salário", "encargos totais", "custo"), ((2, Classification.CUSTO),), percent=frozenset({1}),
)  # fmt: skip
EQ = PdfSyntheticLayout(
    FileType.EQUIPAMENTO, ItemGroup.EQUIPAMENTO, "equipamento", layout.EQUIPMENT_CODE,
    ("custo produtivo", "custo improdutivo"),
    ((0, Classification.PRODUTIVO), (1, Classification.IMPRODUTIVO)),
    has_unit=False, fixed_unit=layout.AN_EQUIPMENT_UNIT,
)  # fmt: skip

_PAGE_NUMBER = re.compile(r"\d{1,5}")


@dataclass
class _Row:
    code: str
    description: list[str]
    unit: str | None
    values: list
    origin: SourceRef
    valid: bool


class SicroSyntheticPdfParser:
    methodology = Methodology.SICRO
    file_format = formats.PDF
    layout: PdfSyntheticLayout

    @property
    def type_file(self) -> FileType:
        return self.layout.type_file

    def parse(self, content: bytes, context: ParseContext) -> ParseResult:
        spec = self.layout
        builder = ResultBuilder(str(self.methodology), str(self.type_file))
        rows: list[_Row] = []
        code_pattern = re.compile(spec.code_pattern)
        unit_x: float | None = None

        for lines in pdf.iter_pages(content):
            current: _Row | None = None  # uma linha da tabela não atravessa páginas
            for index, line in enumerate(lines, start=1):
                unit_header = line.find("Unidade")
                if unit_header is not None and line.find("Código") is not None:
                    unit_x = unit_header.x0
                    continue
                first = line.words[0]
                if code_pattern.fullmatch(first.text) and first.x0 < CODE_LIMIT:
                    current = self._data_row(line, index, unit_x, builder)
                    rows.append(current)
                elif current is not None and not _is_page_number(line, lines):
                    current.description.append(line.text)

        if not rows:
            builder.error(f"nenhuma linha de dados de {spec.noun} foi encontrada no PDF", origin=SourceRef("página 1", 1))

        for row in rows:
            if not row.valid:
                continue
            description = " ".join(row.description)
            unit = row.unit if spec.has_unit else spec.fixed_unit
            builder.items.append(ItemRecord(row.code, description, unit, row.origin))
            for index, classification in spec.monetary:
                builder.monetary_values.append(
                    MonetaryValueRecord(
                        code=row.code,
                        unit=unit,
                        value=row.values[index],
                        group=str(spec.group),
                        classification=str(classification),
                        origin=row.origin,
                    )
                )

        _check_duplicates(builder.items, builder)
        return builder.build()

    def _data_row(self, line: pdf.Line, index: int, unit_x: float | None, builder: ResultBuilder) -> _Row:
        spec = self.layout
        origin = SourceRef(f"página {line.page}", index)
        errors_before = len(builder.issues)
        words = list(line.words)
        code = words.pop(0).text

        count = len(spec.values)
        if len(words) < count + (1 if spec.has_unit else 0) + 1:
            builder.error(f"{spec.noun} {code}: linha com colunas faltando: {line.text!r}", origin=origin)
            builder.attribute(errors_before, code)
            return _Row(code, [], None, [], origin, valid=False)

        value_words, words = words[-count:], words[:-count]
        values = []
        for position, (name, word) in enumerate(zip(spec.values, value_words)):
            text = word.text
            if position in spec.percent:
                values.append(None)  # não gravado; só confere o formato
                if not text.endswith("%"):
                    builder.error(f"{name}: esperado percentual, veio {text!r}", origin=origin, column=name)
                continue
            values.append(_read_value(text, name, origin, builder))

        unit = None
        if spec.has_unit:
            candidate = words[-1]
            if unit_x is not None and candidate.x0 < unit_x - UNIT_MARGIN:
                builder.error(f"{spec.noun} {code}: unidade não encontrada", origin=origin, column="unidade")
            else:
                unit = candidate.text
                words = words[:-1]

        description = " ".join(word.text for word in words)
        if not description:
            builder.error(f"{spec.noun} {code}: descrição vazia", origin=origin, column="descrição")

        builder.attribute(errors_before, code)
        return _Row(code, [description], unit, values, origin, valid=len(builder.issues) == errors_before)


def _is_page_number(line: pdf.Line, lines: list[pdf.Line]) -> bool:
    """Rodapé: a última linha da página, só com um número."""
    return line is lines[-1] and len(line.words) == 1 and _PAGE_NUMBER.fullmatch(line.words[0].text) is not None


class SicroCompositionsPdfParser(SicroSyntheticPdfParser):
    layout = SI


class SicroMaterialsPdfParser(SicroSyntheticPdfParser):
    layout = MA


class SicroWorkmenPdfParser(SicroSyntheticPdfParser):
    layout = MO


class SicroEquipmentPdfParser(SicroSyntheticPdfParser):
    layout = EQ
