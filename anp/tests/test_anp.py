"""App anp: cadastro dos produtos, fila das planilhas, gravação, admin e API."""

import io
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

import workers
from anp import jobs, queue_status
from anp.models import (
    AsphaltPrice,
    AsphaltPriceRevision,
    AsphaltProduct,
    AsphaltProductAlias,
    PricePublication,
    SicroAsphaltMaterial,
)
from anp.seed import PRODUCTS, SICRO
from parsers.testing import xlsx
from parsers_anp import reader

DATA = Path(__file__).resolve().parents[2] / "parsers_anp" / "tests" / "data"
TEST_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
CAP_50_70 = "CIMENTOS ASFÁLTICOS CAP-50-70"


@pytest.fixture(autouse=True)
def _storage(settings):
    settings.STORAGES = TEST_STORAGES


def content(name):
    return (DATA / f"preco-asfalto-{name}.xlsx").read_bytes()


def process(name, data=None):
    upload = jobs.store(name, data if data is not None else content(name.split(".")[0]))
    jobs.drain()
    upload.publication.refresh_from_db()
    return upload.publication


def small_file(price=2.5, product="CIMENTOS ASFÁLTICOS CAP-50-70"):
    rows = [["Mês", "Produto", "Estado", "Preço"], [date(2024, 1, 1), product, "Goiás", price]]
    return xlsx(rows)


# ----------------------------------------------------------------------
# Cadastro
# ----------------------------------------------------------------------


def test_seed_covers_every_product_of_the_real_files():
    known = {alias for _, _, aliases in PRODUCTS for alias in aliases}
    keys = set()
    for name in ("uf", "regiao"):
        keys |= {v.key for v in reader.read(content(name)).values}
    assert keys <= known
    assert {p for *_, p in SICRO} <= {name for name, _, _ in PRODUCTS}


@pytest.mark.django_db
def test_seed_migration():
    assert AsphaltProduct.objects.count() == 29
    assert AsphaltProductAlias.objects.count() == 32
    assert SicroAsphaltMaterial.objects.get(sicro_code="M1943").product.name == CAP_50_70
    assert AsphaltProduct.objects.filter(discontinued_after=date(2015, 8, 1)).count() == 2


# ----------------------------------------------------------------------
# Envio e fila
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_store_refuses_duplicates_and_other_files():
    first = jobs.store("a.xlsx", small_file())
    again = jobs.store("b.xlsx", small_file())
    assert first.publication.status == PricePublication.NA_FILA
    assert again.publication is None and "a.xlsx" in again.message
    assert jobs.store("notas.pdf", b"%PDF").publication is None


@pytest.mark.django_db
def test_zip_is_expanded():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("anp/uf.xlsx", small_file(2.5))
        archive.writestr("anp/regiao.xlsx", small_file(2.6))
        archive.writestr("__MACOSX/anp/._uf.xlsx", b"lixo")
    uploads = jobs.store_many("anp.zip", buffer.getvalue())
    assert [u.name for u in uploads] == ["regiao.xlsx", "uf.xlsx"]
    assert jobs.store_many("ruim.zip", b"nada")[0].message == "zip corrompido"


@pytest.mark.django_db
def test_worker_registration_and_queue_status():
    assert workers.registered()["anp"] is jobs.drain
    jobs.store("a.xlsx", small_file())
    assert queue_status.describe().queued == 1


# ----------------------------------------------------------------------
# Gravação
# ----------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.django_db
def test_process_real_files():
    uf = process("uf.xlsx")
    region = process("regiao.xlsx")

    assert uf.status == region.status == PricePublication.GRAVADO, (uf.summary, region.summary)
    assert (uf.scope, uf.new_values, uf.missing_count) == ("UF", 10683, 108603)
    assert (region.scope, region.new_values) == ("RG", 18000)
    # SBS 55-75 (até ago/2015) e 55-75-E (de set/2015) na mesma série
    polymer = AsphaltProduct.objects.get(name="CAP MODIFICADO POR POLÍMERO 55-75-E")
    months = set(polymer.prices.filter(scope="RG", locality="BR").values_list("month", flat=True))
    assert {date(2015, 8, 1), date(2015, 9, 1)} <= months


@pytest.mark.django_db
def test_revision_and_empty_cell_keeps_price():
    process("a.xlsx", small_file(2.5))
    publication = process("b.xlsx", small_file(2.75))
    assert publication.revised_values == 1
    revision = AsphaltPriceRevision.objects.get()
    assert (revision.old_price, revision.new_price) == (Decimal("2.500000"), Decimal("2.750000"))

    process("c.xlsx", small_file("-"))
    assert AsphaltPrice.objects.get().price == Decimal("2.750000")


@pytest.mark.django_db
def test_unknown_product_refuses_the_file():
    publication = process("a.xlsx", small_file(product="ASFALTO NOVO XYZ"))
    assert publication.status == PricePublication.RECUSADO
    assert "ASFALTO NOVO XYZ" in publication.summary
    assert not AsphaltPrice.objects.exists()


@pytest.mark.django_db
def test_two_names_of_the_same_product_in_the_same_month_conflict():
    rows = [
        ["Mês", "Produto", "Estado", "Preço"],
        [date(2015, 8, 1), "CAP MODIFICADO POR POLÍMERO 55-75-E", "Goiás", 3.0],
        [date(2015, 8, 1), "CIMENTO ASFÁLTICO MODIFICADO POR POLÍMERO SBS 55-75", "Goiás", 3.1],
    ]
    publication = process("a.xlsx", xlsx(rows))
    assert publication.status == PricePublication.RECUSADO
    assert "conflito" in publication.summary


@pytest.mark.django_db
def test_reader_error_refuses_the_file():
    publication = process("a.xlsx", small_file("abc"))
    assert publication.status == PricePublication.RECUSADO
    assert not AsphaltPrice.objects.exists()


# ----------------------------------------------------------------------
# Admin e API
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_admin_upload_and_pages(admin_client):
    url = reverse("admin:core_file_upload")
    assert f'value="anp"' in admin_client.get(url).content.decode()
    response = admin_client.post(url, {"kind": "anp", "files": [SimpleUploadedFile("a.xlsx", small_file())]})
    assert response.status_code == 302
    jobs.drain()
    publication = PricePublication.objects.get()
    assert publication.status == PricePublication.GRAVADO

    pages = [
        reverse("admin:anp_pricepublication_changelist"),
        reverse("admin:anp_pricepublication_change", args=[publication.pk]),
        reverse("admin:anp_asphaltproduct_changelist"),
        reverse("admin:anp_asphaltproduct_change", args=[AsphaltProduct.objects.first().pk]),
        reverse("admin:anp_sicroasphaltmaterial_changelist"),
        reverse("admin:anp_asphaltprice_changelist"),
        reverse("admin:anp_asphaltpricerevision_changelist"),
        reverse("admin:workers_workerheartbeat_changelist"),
        reverse("admin:core_file_changelist"),
    ]
    for page in pages:
        assert admin_client.get(page).status_code == 200, page

    admin_client.post(
        reverse("admin:anp_pricepublication_changelist"),
        {"action": "reprocess", "_selected_action": [publication.pk]},
    )
    publication.refresh_from_db()
    assert publication.status == PricePublication.NA_FILA


def results(response):
    data = response.json()
    return data["results"] if isinstance(data, dict) else data


@pytest.mark.django_db
def test_api(client):
    process("a.xlsx", small_file(2.5))

    products = results(client.get("/precos-asfalticos-produtos/", {"name__icontains": "cap-50-70"}))
    assert [p["name"] for p in products] == [CAP_50_70]
    assert products[0]["sicro_materials"][0]["sicro_code"] == "M1943"

    prices = results(client.get("/precos-asfalticos/", {"locality": "go", "month": "2024-01-01"}))
    assert [(p["name"], p["price"]) for p in prices] == [(CAP_50_70, "2.500000")]

    sicro = results(client.get("/precos-asfalticos-sicro/", {"sicro_code": "M1943", "locality": "GO"}))
    assert len(sicro) == 1
    row = sicro[0]
    assert (row["sicro_description"], row["sicro_unit"], row["price"]) == (
        "Cimento asfáltico de petróleo - CAP 50/70", "t", "2500.0000",
    )  # fmt: skip
    assert (row["anp_product"], row["month"], row["scope"]) == (CAP_50_70, "2024-01-01", "UF")
    assert results(client.get("/precos-asfalticos-sicro/", {"sicro_code": "M1944"})) == []


@pytest.mark.django_db
def test_publications_leave_the_admin_index_and_files_show_the_status(admin_client):
    from core import uploads
    from core.models import File

    index = admin_client.get("/admin/anp/").content.decode()
    assert "Publicaç" not in index  # a lista de publicações saiu do índice do app
    admin_client.post(reverse("admin:core_file_upload"), {"kind": "anp", "files": [SimpleUploadedFile("a.xlsx", small_file())]})
    jobs.drain()
    record = File.objects.get()
    assert uploads.status(record).state == "Gravado"
    assert "Gravado" in admin_client.get(reverse("admin:core_file_changelist")).content.decode()
    assert uploads.reprocess(record) is True


@pytest.mark.django_db
def test_api_materials_revisions_and_publications(client):
    materials = results(client.get("/precos-asfalticos-sicro-materiais/", {"sicro_code": "M2092"}))
    assert [(m["sicro_code"], m["anp_product"]) for m in materials] == [
        ("M2092", "EMULSÃO ASFÁLTICA PARA SERVIÇO DE IMPRIMAÇÃO")
    ]
    assert len(results(client.get("/precos-asfalticos-sicro-materiais/"))) == 14

    process("a.xlsx", small_file(2.5))
    process("b.xlsx", small_file(2.75))
    revisions = results(client.get("/precos-asfalticos-revisoes/", {"locality": "GO", "month_after": "2024-01-01"}))
    assert [(r["name"], r["old_price"], r["new_price"]) for r in revisions] == [
        (CAP_50_70, "2.500000", "2.750000")
    ]

    publications = results(client.get("/precos-asfalticos-publicacoes/", {"scope": "UF"}))
    assert [p["file"]["original_name"] for p in publications] == ["b.xlsx", "a.xlsx"]
    assert publications[0]["revised_values"] == 1 and publications[0]["missing_count"] == 0


@pytest.mark.django_db
def test_grafo_do_icms_segue_a_tabela_de_referencia(client):
    edges = client.get("/aliquotas-icms-interestaduais/").json()
    assert len(edges) == 27 * 27
    rate = {(edge["origin_uf"], edge["destination_uf"]): Decimal(edge["rate"]) for edge in edges}
    # Diagonal: alíquota interna.
    assert (rate["GO", "GO"], rate["BA", "BA"], rate["MA", "MA"], rate["PR", "PR"]) == (19, Decimal("20.5"), 23, Decimal("19.5"))
    # Sul e Sudeste (exceto ES) para N, NE, CO e ES: 7%; entre eles: 12%.
    assert (rate["SP", "GO"], rate["MG", "ES"], rate["RS", "BA"]) == (7, 7, 7)
    assert (rate["SP", "RJ"], rate["PR", "MG"], rate["SC", "RS"]) == (12, 12, 12)
    # Das demais UFs: 12%, inclusive para o Sul e o Sudeste.
    assert (rate["GO", "SP"], rate["ES", "BA"], rate["BA", "GO"], rate["AM", "RS"]) == (12, 12, 12, 12)
    internal = [edge for edge in edges if edge["internal"]]
    assert len(internal) == 27 and all(edge["origin_uf"] == edge["destination_uf"] for edge in internal)

    one = client.get("/aliquotas-icms-interestaduais/", {"origin_uf": "SP", "destination_uf": "DF"}).json()
    assert [(edge["origin_uf"], edge["destination_uf"], edge["rate"]) for edge in one] == [("SP", "DF", "7.0000")]


@pytest.mark.django_db
def test_aliquotas_icms_por_uf_sao_a_diagonal(client):
    from anp.models import IcmsRate

    rows = client.get("/aliquotas-icms/").json()
    assert len(rows) == 27
    assert (rows[0]["uf"], rows[0]["rate"]) == ("AC", "19.0000")
    IcmsRate.objects.filter(origin_uf="GO", destination_uf="GO").update(rate=Decimal("19.5"))
    assert client.get("/aliquotas-icms/", {"uf__in": "GO,BA"}).json()[1] == {
        **client.get("/aliquotas-icms/", {"uf": "GO"}).json()[0], "uf": "GO", "rate": "19.5000",
    }


@pytest.mark.django_db
def test_admin_do_icms_lista_e_matriz(admin_client):
    from anp.models import IcmsRate

    page = admin_client.get(reverse("admin:anp_icmsrate_changelist")).content.decode()
    assert 'name="form-0-rate"' in page and "Ver matriz" in page
    assert admin_client.get(reverse("admin:anp_icmsrate_add")).status_code == 403

    matrix = admin_client.get(reverse("admin:anp_icmsrate_matrix")).content.decode()
    assert matrix.count('name="r_') == 27 * 27
    assert 'name="r_SP_GO"' in matrix

    response = admin_client.post(reverse("admin:anp_icmsrate_matrix"), {"r_SP_GO": "4", "r_GO_GO": "19"})
    assert response.status_code == 302
    assert IcmsRate.objects.get(origin_uf="SP", destination_uf="GO").rate == 4
    # Valor inválido: nada muda e a matriz mostra o erro.
    response = admin_client.post(reverse("admin:anp_icmsrate_matrix"), {"r_SP_GO": "abc", "r_SP_DF": "150"})
    assert response.status_code == 200
    assert "não é número" in response.content.decode() and "de 0 a 100" in response.content.decode()
    assert IcmsRate.objects.get(origin_uf="SP", destination_uf="GO").rate == 4


@pytest.mark.django_db
def test_origens_asfalticas(client, admin_client):
    from anp.models import AsphaltOrigin, AsphaltProduct, SicroAsphaltMaterial

    product = AsphaltProduct.objects.create(name="CAP 50/70 (teste)")
    cap = SicroAsphaltMaterial.objects.create(product=product, sicro_code="X0104", sicro_description="CAP 50/70")
    refinery = AsphaltOrigin.objects.create(name="REGAP", municipality="Betim", uf="MG")
    distributor = AsphaltOrigin.objects.create(name="Distribuidora", municipality="Senador Canedo", uf="GO")
    distributor.materials.add(cap)
    AsphaltOrigin.objects.create(name="Inativa", municipality="Paulínia", uf="SP", active=False)

    rows = client.get("/origens-asfalticas/").json()
    assert [row["name"] for row in rows] == ["Distribuidora", "REGAP", "Inativa"]
    assert rows[0]["material_codes"] == ["X0104"]
    assert rows[1] == {
        "id": refinery.pk, "name": "REGAP", "kind": "", "code": "", "company": "",
        "municipality": "Betim", "uf": "MG", "latitude": None, "longitude": None,
        "material_codes": [], "active": True, "notes": "",
    }
    assert len(client.get("/origens-asfalticas/", {"active": "true"}).json()) == 2
    assert [row["id"] for row in client.get("/origens-asfalticas/", {"id__in": str(refinery.pk)}).json()] == [
        refinery.pk
    ]

    page = admin_client.get(reverse("admin:anp_asphaltorigin_changelist")).content.decode()
    assert "REGAP" in page and "todos" in page
    assert admin_client.get(reverse("admin:anp_asphaltorigin_add")).status_code == 200


@pytest.mark.django_db
def test_precos_de_varias_localidades_numa_consulta(client):
    process("a.xlsx", small_file(2.5))
    base = AsphaltPrice.objects.get(locality="GO", month=date(2024, 1, 1))
    for locality in ("DF", "MG"):
        AsphaltPrice.objects.create(
            product=base.product, scope=base.scope, locality=locality, month=base.month, price=base.price,
        )

    prices = results(client.get("/precos-asfalticos/", {"locality__in": "GO,DF", "month": "2024-01-01"}))
    assert sorted(p["locality"] for p in prices) == ["DF", "GO"]
