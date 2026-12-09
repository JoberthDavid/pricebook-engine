"""
Layout dos sintéticos do SICRO: colunas, detector e valores monetários.

Os valores reproduzem o caminho antigo, removido na fase 7
(`core/usefuls/synthetic_validator.py`:
ROW_VALIDATORS, COLUMNS_BY_TYPE e NUMERIC_COLUMNS_BY_TYPE; e
`core/usefuls/processing_file.py`: MonetaryValuePreparer). Mudar algo
aqui muda o que é lido, e os testes de equivalência e de referência
devem acusar.
"""

from __future__ import annotations

from dataclasses import dataclass

from structures.choices import Classification, FileType, ItemGroup

# Padrões de código (os mesmos de structures.codes)
COMPOSITION_CODE = r"\d{7}"
EQUIPMENT_CODE = r"[EA]\d{4}"
WORKMAN_CODE = r"P\d{4}"
MATERIAL_CODE = r"M\d{4}"

# Célula numérica sem valor nos sintéticos. O caminho antigo troca por 0
# (`replace("-", 0)`) antes de converter.
DASH = "-"

# Tipos de checagem do detector da primeira linha de dados
TEXT = "text"
NUMERIC = "numeric"
NUMERIC_OR_DASH = "numeric_or_dash"


@dataclass(frozen=True)
class NumberColumn:
    index: int
    field: str  # nome usado nas mensagens
    detect: str  # NUMERIC ou NUMERIC_OR_DASH


@dataclass(frozen=True)
class SyntheticLayout:
    type_file: FileType
    group: ItemGroup
    noun: str  # "composição", "material"… (mensagens)
    code_pattern: str
    numbers: tuple[NumberColumn, ...]
    # (índice da coluna, classificação) de cada valor monetário gravado
    monetary: tuple[tuple[int, Classification], ...]
    unit_column: int | None = 2
    fixed_unit: str | None = None  # EQ: a planilha não tem unidade
    code_column: int = 0
    description_column: int = 1


# Código | Descrição do Serviço | Unidade | Custo Unitário
SI = SyntheticLayout(
    type_file=FileType.SINTETICO,
    group=ItemGroup.COMPOSICAO,
    noun="composição",
    code_pattern=COMPOSITION_CODE,
    numbers=(NumberColumn(3, "custo unitário", NUMERIC),),
    monetary=((3, Classification.PRECO),),
)

# Código | Descrição | Unidade | Preço Unitário (R$)
MA = SyntheticLayout(
    type_file=FileType.MATERIAL,
    group=ItemGroup.MATERIAL,
    noun="material",
    code_pattern=MATERIAL_CODE,
    numbers=(NumberColumn(3, "preço unitário", NUMERIC_OR_DASH),),
    monetary=((3, Classification.CUSTO),),
)

# Código | Descrição | Unidade | Salário | Encargos Totais | Custo | Periculosidade/Insalubridade
MO = SyntheticLayout(
    type_file=FileType.MAODEOBRA,
    group=ItemGroup.MAODEOBRA,
    noun="mão de obra",
    code_pattern=WORKMAN_CODE,
    numbers=(
        NumberColumn(3, "salário", NUMERIC_OR_DASH),
        NumberColumn(4, "encargos totais", NUMERIC_OR_DASH),
        NumberColumn(5, "custo", NUMERIC_OR_DASH),
        NumberColumn(6, "periculosidade/insalubridade", NUMERIC_OR_DASH),
    ),
    monetary=((5, Classification.CUSTO),),
)

# Código | Descrição | Valor de Aquisição | Depreciação | Oportunidade de Capital |
# Seguros e Impostos | Manutenção | Operação | Mão de Obra de Operação |
# Custo Produtivo | Custo Improdutivo
EQ = SyntheticLayout(
    type_file=FileType.EQUIPAMENTO,
    group=ItemGroup.EQUIPAMENTO,
    noun="equipamento",
    code_pattern=EQUIPMENT_CODE,
    numbers=(
        NumberColumn(2, "valor de aquisição", NUMERIC_OR_DASH),
        NumberColumn(3, "depreciação", NUMERIC_OR_DASH),
        NumberColumn(4, "oportunidade de capital", NUMERIC_OR_DASH),
        NumberColumn(5, "seguros e impostos", NUMERIC_OR_DASH),
        NumberColumn(6, "manutenção", NUMERIC_OR_DASH),
        NumberColumn(7, "operação", NUMERIC_OR_DASH),
        NumberColumn(8, "mão de obra de operação", NUMERIC_OR_DASH),
        NumberColumn(9, "custo produtivo", NUMERIC_OR_DASH),
        NumberColumn(10, "custo improdutivo", NUMERIC_OR_DASH),
    ),
    monetary=((9, Classification.PRODUTIVO), (10, Classification.IMPRODUTIVO)),
    unit_column=None,
    fixed_unit="h",
)

SYNTHETIC_LAYOUTS = (SI, MA, MO, EQ)


# ----------------------------------------------------------------------
# Analítico (AN)
#
# O caminho antigo lê o analítico com pandas (read_excel com names= de 9
# colunas, o que descarta a primeira linha da planilha como cabeçalho) e
# troca vazio por 0 na coluna de produção (índice 7). As posições abaixo
# são as dessas 9 colunas.
# ----------------------------------------------------------------------

AN_CODE = 0  # df_code
AN_DESCRIPTION = 1  # df_description
AN_QUANTITY = 2  # df_quantity
AN_PRODUCTIVE_USE = 3  # df_productive_use
AN_UNPRODUCTIVE_USE = 4  # df_unproductive_use
AN_PRODUCTIVE_COST = 5  # df_productive_cost
AN_UNPRODUCTIVE_COST = 6  # df_unproductive_cost
AN_PRODUCTION = 7  # df_production
AN_UNIT = 8  # df_unit

# Marcadores de cada bloco de composição, comparados sem strip, como no
# caminho antigo (BasicDataCompositionPreparer):
#   coluna 0 == AN_BANNER          → FIC na coluna 7
#   coluna 0 == AN_UNIT_COST       → produção na coluna 7, unidade na 8
#   coluna 7 == AN_VALUES          → código (0) e descrição (1) da composição
AN_BANNER = "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO"
AN_UNIT_COST = "Custo Unitário de Referência"
AN_VALUES = "Valores em reais (R$)"

# Unidade gravada para todo equipamento usado numa composição.
AN_EQUIPMENT_UNIT = "h"
