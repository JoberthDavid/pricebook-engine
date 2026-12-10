"""Endpoint de validações das composições (gravado pelo composition-engine)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from core.models import Composition, GenericItem, SourceFile, Unit
from validations.models import CompositionValidation

URL = "/validacoes-composicoes/"
TOKEN = "segredo-de-teste"


@pytest.fixture
def engine(settings):
    settings.COMPOSITION_ENGINE_TOKEN = TOKEN
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {TOKEN}")
    return client


def source_file(type_file, uf="DF", type_system="ON"):
    return SourceFile.objects.create(
        methodology="SC", uf=uf, type_system=type_system, type_file=type_file, data_base=date(2023, 7, 1),
        source_file=f"{type_file}-{uf}-{type_system}.xlsx",
    )  # fmt: skip


@pytest.fixture
def analytic(db):
    """O SI de DF (preços da UF), depois de gravado o analítico do mês com duas composições."""
    an = source_file("AN")
    unit = Unit.objects.create(unit="m³")
    for code in ("0307731", "0307732"):
        composition = Composition.objects.create(
            generic_item=GenericItem.objects.create(code=code),
            unit=unit,
            production=Decimal("1"),
            composition_group="03",
        )
        composition.source_files.add(an)
    return source_file("SI")


def batch(source_file, *results, version="1.0.0"):
    return {"source_file": source_file.pk, "engine_version": version, "results": list(results)}


def result(code="0307731", status="VA", computed="10.00000", reference="10.00000", message=""):
    return {"code": code, "status": status, "computed_cost": computed, "reference_cost": reference, "message": message}


def post(client, payload):
    return client.post(URL, payload, format="json")


@pytest.mark.django_db
def test_saves_results_and_computes_the_difference(engine, analytic):
    response = post(engine, batch(analytic, result(), result("0307732", "DI", "12.50000", "12.00000", "material")))

    assert response.status_code == 200, response.content
    assert response.json() == {"saved": 2, "errors": []}
    divergent = CompositionValidation.objects.get(composition__generic_item__code="0307732")
    assert (divergent.status, divergent.difference, divergent.message, divergent.engine_version) == (
        "DI",
        Decimal("0.50000"),
        "material",
        "1.0.0",
    )


@pytest.mark.django_db
def test_validating_again_replaces_the_previous_result(engine, analytic):
    post(engine, batch(analytic, result(status="DI", computed="11")))
    response = post(engine, batch(analytic, result(status="VA"), version="1.1.0"))

    assert response.json()["saved"] == 1
    (validation,) = CompositionValidation.objects.all()
    assert (validation.status, validation.difference, validation.engine_version) == ("VA", Decimal(0), "1.1.0")


@pytest.mark.django_db
def test_unknown_and_repeated_codes_are_reported_without_blocking_the_others(engine, analytic):
    response = post(engine, batch(analytic, result(), result("9999999"), result()))

    assert response.json() == {
        "saved": 1,
        "errors": [
            {"code": "9999999", "error": "composição não encontrada no analítico do mês"},
            {"code": "0307731", "error": "código repetido no envio; vale o primeiro"},
        ],
    }


@pytest.mark.django_db
def test_costs_are_optional_for_calculation_errors(engine, analytic):
    response = post(engine, batch(analytic, {"code": "0307731", "status": "ER", "message": "insumo sem preço"}))

    assert response.json()["saved"] == 1
    validation = CompositionValidation.objects.get()
    assert (validation.status, validation.computed_cost, validation.difference) == ("ER", None, None)


@pytest.mark.django_db
def test_only_the_composition_synthetic_is_accepted(engine, analytic):
    an = SourceFile.objects.get(type_file="AN")
    response = post(engine, batch(an, result()))

    assert response.status_code == 400 and "type_file SI" in str(response.json()["source_file"])


@pytest.mark.django_db
def test_each_uf_and_system_has_its_own_validation(engine, analytic):
    """A mesma composição (estrutura do mês) é validada contra os preços de cada UF e sistema."""
    goias = source_file("SI", uf="GO")
    relieved = source_file("SI", type_system="DS")

    post(engine, batch(analytic, result(status="VA")))
    post(engine, batch(goias, result(status="DI", computed="11")))
    post(engine, batch(relieved, result(status="VA")))

    rows = CompositionValidation.objects.order_by("source_file__uf", "source_file__type_system")
    assert [(v.source_file.uf, v.source_file.type_system, v.status) for v in rows] == [
        ("DF", "DS", "VA"),
        ("DF", "ON", "VA"),
        ("GO", "ON", "DI"),
    ]
    assert len({v.composition_id for v in rows}) == 1


@pytest.mark.django_db
def test_invalid_status_is_rejected(engine, analytic):
    assert post(engine, batch(analytic, result(status="OK"))).status_code == 400
    assert not CompositionValidation.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize("header", [None, "Token errado", f"Bearer {TOKEN}"])
def test_writing_requires_the_token(settings, analytic, header):
    settings.COMPOSITION_ENGINE_TOKEN = TOKEN
    client = APIClient()
    if header:
        client.credentials(HTTP_AUTHORIZATION=header)

    assert post(client, batch(analytic, result())).status_code in (401, 403)
    assert not CompositionValidation.objects.exists()


@pytest.mark.django_db
def test_writing_is_off_without_a_configured_token(settings, analytic):
    settings.COMPOSITION_ENGINE_TOKEN = ""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Token ")

    assert post(client, batch(analytic, result())).status_code in (401, 403)


@pytest.mark.django_db
def test_reading_is_open_and_filterable(engine, analytic):
    post(engine, batch(analytic, result(), result("0307732", "DI", "2", "1")))
    anonymous = APIClient()

    everything = anonymous.get(URL).json()
    divergent = anonymous.get(URL, {"status": "DI"}).json()
    by_code = anonymous.get(URL, {"code": "0307731", "data_base": "2023-07-01", "uf": "DF", "type_system": "ON"}).json()

    assert everything["count"] == 2
    assert [row["code"] for row in divergent["results"]] == ["0307732"]
    (row,) = by_code["results"]
    assert (row["status"], row["source_file"], row["data_base"], row["uf"], row["type_system"]) == (
        "VA",
        analytic.pk,
        "2023-07-01",
        "DF",
        "ON",
    )


@pytest.mark.django_db
def test_admin_filter_by_validation(admin_client, engine, analytic, settings):
    from django.urls import reverse

    from ingestion.tests.test_upload import TEST_STORAGES

    settings.STORAGES = TEST_STORAGES
    post(engine, batch(analytic, result("0307732", "DI", "2", "1")))
    url = reverse("admin:core_composition_changelist")

    def codes(value):
        response = admin_client.get(url, {"validacao": value})
        assert response.status_code == 200
        return sorted(c.generic_item.code for c in response.context["cl"].result_list)

    assert codes("DI") == ["0307732"]
    assert codes("VA") == []
    assert codes("nenhuma") == ["0307731"]
    assert admin_client.get(reverse("admin:validations_compositionvalidation_changelist")).status_code == 200
    composition = Composition.objects.get(generic_item__code="0307732")
    page = admin_client.get(reverse("admin:core_composition_change", args=[composition.pk]))
    assert page.status_code == 200 and "Validações pelo composition-engine" in page.content.decode()
