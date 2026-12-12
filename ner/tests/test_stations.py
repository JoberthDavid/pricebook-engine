from decimal import Decimal

import pytest
from django.core.management import CommandError, call_command

from ner.models import PluviometricStation
from ner.stations import EXPECTED_STATIONS, StationFileError, read_stations

pytestmark = pytest.mark.django_db

URL = "/estacoes-pluviometricas/"
HEADER = "code,name,municipality,state,latitude,longitude,operator,nd,nere\n"


def test_migracao_cadastra_as_estacoes_da_norma():
    assert PluviometricStation.objects.count() == EXPECTED_STATIONS
    rio_branco = PluviometricStation.objects.get(code="967000")
    assert (rio_branco.name, rio_branco.state, rio_branco.nere) == ("Rio Branco", "AC", Decimal("5.80"))
    assert rio_branco.nd == Decimal("0.037440")
    assert rio_branco.norm_reference == "DNIT 182/2018 - PRO"


def test_lista_todas_sem_paginacao(client):
    data = client.get(URL).json()
    assert isinstance(data, list)
    assert len(data) == EXPECTED_STATIONS
    assert data[0]["code"] == min(item["code"] for item in data)
    assert set(data[0]) == {
        "id", "code", "name", "municipality", "state", "operator",
        "latitude", "longitude", "nd", "nere", "norm_reference",
    }  # fmt: skip


def test_filtros(client):
    assert [s["code"] for s in client.get(URL, {"code": "967000"}).json()] == ["967000"]
    assert [s["code"] for s in client.get(URL, {"code__in": "1067003,967000"}).json()] == ["1067003", "967000"]
    assert {s["state"] for s in client.get(URL, {"state": "ac"}).json()} == {"AC"}
    assert [s["code"] for s in client.get(URL, {"search": "capixaba"}).json()] == ["1067003"]
    assert client.get(URL, {"municipality": "rio bran"}).json()[0]["code"] == "967000"


def test_le_e_detalha(client):
    station = PluviometricStation.objects.get(code="967000")
    assert client.get(f"{URL}{station.pk}/").json()["name"] == "Rio Branco"


@pytest.mark.real_auth
def test_exige_token(client):
    assert client.get(URL).status_code in (401, 403)


def test_comando_atualiza_por_codigo(tmp_path):
    path = tmp_path / "estacoes.csv"
    path.write_text(HEADER + "967000,Rio Branco Novo,Rio Branco,ac,-9.9,-67.8,INMET,0.04,6\n", encoding="utf-8")

    call_command("import_ner_stations", str(path), "--any-count")

    station = PluviometricStation.objects.get(code="967000")
    assert (station.name, station.nere) == ("Rio Branco Novo", Decimal("6.00"))
    assert PluviometricStation.objects.count() == EXPECTED_STATIONS


def test_comando_exige_as_82_estacoes(tmp_path):
    path = tmp_path / "estacoes.csv"
    path.write_text(HEADER + "1,A,B,DF,-15,-47,INMET,,5\n", encoding="utf-8")
    with pytest.raises(CommandError, match="82"):
        call_command("import_ner_stations", str(path))


@pytest.mark.parametrize(
    "line, message",
    [
        ("1,A,B,DF,-15,-47,INMET,,13\n", "NERE"),
        ("1,A,B,DFX,-15,-47,INMET,,5\n", "UF"),
        ("1,A,B,DF,-95,-47,INMET,,5\n", "latitude"),
        ("1,,B,DF,-15,-47,INMET,,5\n", "nome"),
    ],
)
def test_validacao_do_csv(tmp_path, line, message):
    path = tmp_path / "estacoes.csv"
    path.write_text(HEADER + line, encoding="utf-8")
    with pytest.raises(StationFileError, match=message):
        read_stations(path, expected=None)


def test_codigo_repetido(tmp_path):
    path = tmp_path / "estacoes.csv"
    path.write_text(HEADER + "1,A,B,DF,-15,-47,INMET,,5\n" * 2, encoding="utf-8")
    with pytest.raises(StationFileError, match="repetidos"):
        read_stations(path, expected=None)
