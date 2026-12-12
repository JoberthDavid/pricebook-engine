"""
Dois analíticos (duas datas-base) no mesmo banco.

Composição e insumo iguais nos dois meses são um registro só, ligado aos
dois arquivos; o que muda vira outro registro. A estrutura de cada
data-base, pela API, é só a do analítico dela.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from ingestion import pipeline
from parsers.testing import xlsx
from sicro.models import (
    AuxiliaryActivityItem,
    Composition,
    MaterialItem,
    SourceFile,
    WorkmanItem,
)

pytest.importorskip("python_calamine")

N = None
BANNER = "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO"
JAN_2017 = date(2017, 1, 1)
JUL_2023 = date(2023, 7, 1)
MONTH = {JAN_2017: "Janeiro/2017", JUL_2023: "Julho/2023"}


def source_file(data_base, type_file, type_system="ON") -> SourceFile:
    return SourceFile.objects.create(
        methodology="SC", uf="DF", type_system=type_system, type_file=type_file, data_base=data_base
    )


def load_month(data_base, *, production=2, labor_quantity=2, with_auxiliary=True) -> SourceFile:
    """Sintéticos e analítico de um mês, com a composição 1000001."""
    pipeline.process(
        xlsx([["1000001", "Base de concreto", "m³", 500], ["1107892", "Concreto", "m³", 400]]),
        source_file(data_base, "SI"),
    )
    pipeline.process(xlsx([["M0798", "Apoio de neoprene", "dm³", 86.9343]]), source_file(data_base, "MA", "NA"))
    pipeline.process(xlsx([["P9821", "Pedreiro", "h", 10, 1.5, 27.5638, 0]]), source_file(data_base, "MO"))
    pipeline.process(xlsx([["E9571", "Betoneira", 1, 2, 3, 4, 5, 6, 7, 1.2, 0.4]]), source_file(data_base, "EQ"))

    rows = [
        ["CGCIT", N, N, N, N, N, N, N, "DNIT"],
        [BANNER, N, N, "Distrito Federal"],
        ["Custo Unitário de Referência", N, N, MONTH[data_base], N, N, "Produção da equipe ", production, "m³"],
        ["1000001", "Base de concreto", N, N, N, N, N, "Valores em reais (R$)"],
        ["P9821", "Pedreiro", labor_quantity, "h", N, 27.5638, N, N, 55.1276],
        ["M0798", "Apoio de neoprene", 1, "dm³", N, 86.9343, N, N, 86.9343],
    ]
    if with_auxiliary:
        rows.append(["1107892", "Concreto", 0.25, "m³", N, 400, N, N, 100])

    analytic = source_file(data_base, "AN")
    pipeline.process(xlsx(rows), analytic)
    return analytic


def api_client() -> APIClient:
    client = APIClient()
    client.force_authenticate(
        user=SimpleNamespace(is_authenticated=True, is_anonymous=False),
        token={"scope": ["sicro:read"]},
    )
    return client


def structure(client, data_base):
    """Insumos da 1000001 como o composition-engine os lê."""
    composition = client.get(
        "/composicoes/", {"generic_item__code__in": "1000001", "data_base": data_base.isoformat()}
    ).json()["results"]
    activities = client.get(
        "/compositions/activities/", {"composition_code__in": "1000001", "data_base": data_base.isoformat()}
    ).json()
    activities = activities["results"] if isinstance(activities, dict) else activities
    return composition, activities


@pytest.mark.django_db
def test_mesmo_cabecalho_compartilha_composicao_e_separa_insumos():
    an_2017 = load_month(JAN_2017, labor_quantity=2)
    an_2023 = load_month(JUL_2023, labor_quantity=3, with_auxiliary=False)

    # Um registro de composição, ligado aos dois analíticos.
    composition = Composition.objects.get()
    assert set(composition.source_files.all()) == {an_2017, an_2023}

    # Insumo igual: um registro nos dois meses.
    material = MaterialItem.objects.get()
    assert set(material.source_files.all()) == {an_2017, an_2023}

    # Quantidade mudou: um registro por mês, cada um no seu analítico.
    labor = {str(item.input_quantity.normalize()): set(item.source_files.all()) for item in WorkmanItem.objects.all()}
    assert labor == {"2": {an_2017}, "3": {an_2023}}

    # Auxiliar só em 2017.
    assert set(AuxiliaryActivityItem.objects.get().source_files.all()) == {an_2017}

    client = api_client()

    composition_2017, activities_2017 = structure(client, JAN_2017)
    assert len(composition_2017) == 1
    assert [w["input_quantity"] for w in composition_2017[0]["workmen"]] == ["2.00000"]
    assert len(composition_2017[0]["materials"]) == 1
    assert len(activities_2017) == 1

    composition_2023, activities_2023 = structure(client, JUL_2023)
    assert len(composition_2023) == 1
    assert [w["input_quantity"] for w in composition_2023[0]["workmen"]] == ["3.00000"]
    assert len(composition_2023[0]["materials"]) == 1
    assert activities_2023 == []

    # Workmen pela rota otimizada, filtro pela data-base do insumo.
    workmen_2023 = client.get(
        "/compositions/workmen/", {"composition_code__in": "1000001", "data_base": "2023-07-01"}
    ).json()
    workmen_2023 = workmen_2023["results"] if isinstance(workmen_2023, dict) else workmen_2023
    assert len(workmen_2023) == 1


@pytest.mark.django_db
def test_cabecalho_diferente_e_outra_composicao_so_no_seu_mes():
    an_2017 = load_month(JAN_2017, production=2)
    an_2023 = load_month(JUL_2023, production=3)

    by_production = {
        str(c.production.normalize()): set(c.source_files.all()) for c in Composition.objects.all()
    }
    assert by_production == {"2": {an_2017}, "3": {an_2023}}

    client = api_client()
    for data_base, production in ((JAN_2017, "2.00000"), (JUL_2023, "3.00000")):
        composition, activities = structure(client, data_base)
        assert [c["production"] for c in composition] == [production]
        assert len(composition[0]["workmen"]) == 1
        assert len(activities) == 1


@pytest.mark.django_db
def test_reprocessar_um_mes_nao_mistura_o_outro():
    load_month(JAN_2017, labor_quantity=2)
    an_2023 = load_month(JUL_2023, labor_quantity=3)
    pipeline.process(
        xlsx(
            [
                ["CGCIT", N, N, N, N, N, N, N, "DNIT"],
                [BANNER, N, N, "Distrito Federal"],
                ["Custo Unitário de Referência", N, N, "Julho/2023", N, N, "Produção da equipe ", 2, "m³"],
                ["1000001", "Base de concreto", N, N, N, N, N, "Valores em reais (R$)"],
                ["P9821", "Pedreiro", 3, "h", N, 27.5638, N, N, 82.6914],
                ["M0798", "Apoio de neoprene", 1, "dm³", N, 86.9343, N, N, 86.9343],
                ["1107892", "Concreto", 0.25, "m³", N, 400, N, N, 100],
            ]
        ),
        an_2023,
    )

    composition_2023, _ = structure(api_client(), JUL_2023)
    assert [w["input_quantity"] for w in composition_2023[0]["workmen"]] == ["3.00000"]
