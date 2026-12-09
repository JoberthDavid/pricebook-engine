"""
Equivalência entre os parsers novos e a preparação antiga (pandas), linha
a linha, nas planilhas dos casos de referência.

Enquanto a fase 5 não liga os parsers à gravação, este é o teste que
garante que eles leem o mesmo que o caminho antigo. A fase 4 acrescenta
MA, MO e EQ.

Precisa do Django porque o caminho antigo importa os models.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from core.usefuls.synthetic_validator import prepare_synthetic_dataframe
from ingestion.reference.cases import discover_cases
from parsers import registry
from parsers.base import ParseContext
from parsers_sicro.synthetic import (
    SicroCompositionsParser,
    SicroEquipmentParser,
    SicroMaterialsParser,
    SicroWorkmenParser,
)

pytest.importorskip("python_calamine")

# Colunas do DataFrame antigo que viram valor monetário, por tipo, na
# ordem em que o parser novo gera os MonetaryValueRecord de cada linha.
MONETARY_COLUMNS = {
    "SI": [("monetary_value", "PC")],
    "MA": [("monetary_value", "CT")],
    "MO": [("monetary_value", "CT")],
    "EQ": [("productive_cost", "PR"), ("unproductive_cost", "IM")],
}
PARSED_TYPES = set(MONETARY_COLUMNS)

FILES = [
    (case, reference_file)
    for case in discover_cases()
    for reference_file in case.files
    if reference_file.type_file in PARSED_TYPES and case.locate(reference_file) is not None
]


def _old_values(content: bytes, type_file: str) -> list[tuple]:
    """(código, descrição, unidade, classificação, valor) por valor monetário."""
    data_frame = prepare_synthetic_dataframe(content, type_file).data_frame
    return [
        (row["code"], row["description"], row["unit"], classification, float(row[column]))
        for row in data_frame.to_dict("records")
        for column, classification in MONETARY_COLUMNS[type_file]
    ]


@pytest.mark.parametrize(
    "case, reference_file",
    FILES,
    ids=[f"{case.name}/{f.file}" for case, f in FILES],
)
def test_synthetic_parser_matches_old_preparation(case, reference_file):
    content = case.locate(reference_file).read_bytes()
    parser = registry.get(reference_file.methodology, reference_file.type_file)
    context = ParseContext(
        reference_file.methodology,
        reference_file.type_file,
        reference_file.uf,
        reference_file.type_system,
        reference_file.data_base,
    )

    result = parser.parse(content, context)
    old = _old_values(content, reference_file.type_file)

    assert result.ok, [str(issue) for issue in result.errors[:10]]
    per_row = len(MONETARY_COLUMNS[reference_file.type_file])
    assert len(result.items) * per_row == len(result.monetary_values) == len(old)

    descriptions = [item.description for item in result.items for _ in range(per_row)]
    differences = []
    for (code, description, unit, classification, value), money, new_description in zip(
        old, result.monetary_values, descriptions
    ):
        new = (money.code, new_description, money.unit, money.classification)
        same_value = money.value == Decimal(repr(value)) and float(money.value) == value
        if new != (code, description, unit, classification) or not same_value:
            differences.append(
                f"linha {money.origin.row}: antigo={(code, description, unit, classification, value)!r} "
                f"novo={new + (money.value,)!r}"
            )
    assert not differences, "\n".join(differences[:10])


def test_there_is_a_file_for_each_parsed_type():
    assert {f.type_file for _, f in FILES} == PARSED_TYPES


def test_sicro_parsers_are_registered_by_the_app():
    assert isinstance(registry.get("SC", "SI"), SicroCompositionsParser)
    assert isinstance(registry.get("SC", "MA"), SicroMaterialsParser)
    assert isinstance(registry.get("SC", "MO"), SicroWorkmenParser)
    assert isinstance(registry.get("SC", "EQ"), SicroEquipmentParser)
    assert {("SC", t) for t in PARSED_TYPES} <= set(registry.available())


def test_context_defaults():
    context = ParseContext("SC", "SI", "DF", "ON", date(2023, 7, 1))
    assert context.reader == "calamine" and context.sheet_name is None


# ----------------------------------------------------------------------
# Analítico (fase 6)
# ----------------------------------------------------------------------
#
# As duas passadas antigas (BasicDataCompositionPreparer e
# AllocationPreparer) consultam o banco, então não dá para chamá-las sem
# gravar. _old_analytic é uma cópia delas sobre o mesmo DataFrame do
# pandas, trocando cada consulta ao banco pela própria chave (código,
# descrição, unidade). O banco gravado pelos dois caminhos é comparado
# pelo teste de referência; aqui, registro a registro.

import re  # noqa: E402
from io import BytesIO  # noqa: E402

import pandas as pd  # noqa: E402

from core.usefuls.choices import (  # noqa: E402
    df_code,
    df_description,
    df_production,
    df_productive_cost,
    df_productive_use,
    df_quantity,
    df_unit,
    df_unproductive_cost,
    df_unproductive_use,
)

AN_FILES = [
    (case, f)
    for case in discover_cases()
    for f in case.files
    if f.type_file == "AN" and case.locate(f) is not None
]


def _old_analytic(content: bytes):
    names = [
        df_code, df_description, df_quantity, df_productive_use, df_unproductive_use,
        df_productive_cost, df_unproductive_cost, df_production, df_unit,
    ]  # fmt: skip
    data_frame = pd.read_excel(BytesIO(content), names=names)
    data_frame[df_production] = data_frame[df_production].fillna(0.0)

    fic, production, unit, code, description = [], [], [], [], []
    for _, row in data_frame.iterrows():
        if row[df_code] == "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO":
            fic.append(row[df_production])
        elif row[df_code] == "Custo Unitário de Referência":
            production.append(row[df_production])
            unit.append(row[df_unit])
        elif row[df_production] == "Valores em reais (R$)":
            code.append(row[df_code])
            description.append(row[df_description])
    compositions = [
        (code[i], description[i], unit[i], fic[i], production[i], code[i][:2]) for i in range(len(code))
    ]

    inputs, composition = [], None
    for _, row in data_frame.iterrows():
        c, q, pu = row[df_code], row[df_quantity], row[df_productive_use]
        uu, pc, uc, pr = row[df_unproductive_use], row[df_productive_cost], row[df_unproductive_cost], row[df_production]
        text_unit = type(pu) is str
        if pr == "Valores em reais (R$)":
            composition = c
        elif re.match(r"[EA]\d{4}", str(c)):
            inputs.append((composition, "EQ", c, q, "h", pu, None))
        elif re.match(r"[P]\d{4}", str(c)):
            inputs.append((composition, "MO", c, q, pu, None, None))
        elif re.match(r"[M]\d{4}", str(c)) and text_unit and not re.match(r"\d{7}", str(uu)) and not re.match(r"\d{7}", str(pr)):
            inputs.append((composition, "MA", c, q, pu, None, None))
        elif re.match(r"\d{7}", str(c)) and text_unit and not re.match(r"\d{7}", str(uu)) and not re.match(r"\d{7}", str(pr)):
            inputs.append((composition, "AX", c, q, pu, None, None))
        elif re.match(r"\d{7}", str(q)):
            inputs.append((composition, "TF", q, pu, uu, None, c))
        elif re.match(r"\d{7}", str(uu)) and re.match(r"\d{7}", str(pc)) and re.match(r"\d{7}", str(uc)):
            inputs.append((composition, "LN", uu, q, pu, None, c))
            inputs.append((composition, "RP", pc, q, pu, None, c))
            inputs.append((composition, "PV", uc, q, pu, None, c))
        elif re.match(r"\d{7}", str(pr)) and text_unit:
            inputs.append((composition, "FO", pr, q, pu, None, c))
    return compositions, inputs


def _decimal(value):
    return None if value is None else Decimal(repr(float(value)))


@pytest.mark.parametrize("case, reference_file", AN_FILES, ids=[f"{c.name}/{f.file}" for c, f in AN_FILES])
def test_analytic_parser_matches_old_preparation(case, reference_file):
    content = case.locate(reference_file).read_bytes()
    parser = registry.get("SC", "AN")
    result = parser.parse(
        content,
        ParseContext("SC", "AN", reference_file.uf, reference_file.type_system, reference_file.data_base),
    )
    old_compositions, old_inputs = _old_analytic(content)

    assert result.ok, [str(issue) for issue in result.errors[:10]]

    new_compositions = [(c.code, c.description, c.unit, c.fic, c.production, c.group) for c in result.compositions]
    expected = [(a, b, u, _decimal(f), _decimal(p), g) for a, b, u, f, p, g in old_compositions]
    assert len(new_compositions) == len(expected)
    differences = [f"{a!r} != {b!r}" for a, b in zip(expected, new_compositions) if a != b]
    assert not differences, "\n".join(differences[:10])

    new_inputs = [
        (c.code, i.kind, i.code, i.quantity, i.unit, i.use, i.proprietary_code)
        for c in result.compositions
        for i in c.inputs
    ]
    expected_inputs = [
        (comp, kind, str(code), _decimal(q), unit, _decimal(use) if use is not None else None, proprietary)
        for comp, kind, code, q, unit, use, proprietary in old_inputs
    ]
    assert len(new_inputs) == len(expected_inputs)
    differences = [f"{a!r} != {b!r}" for a, b in zip(expected_inputs, new_inputs) if a != b]
    assert not differences, "\n".join(differences[:10])


def test_analytic_parser_is_registered():
    from parsers_sicro.analytic import SicroAnalyticParser

    assert isinstance(registry.get("SC", "AN"), SicroAnalyticParser)

