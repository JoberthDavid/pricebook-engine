"""App indices: cadastro das séries, fila dos PDFs, gravação, admin e API."""

import io
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

import workers
from indices import jobs, queue_status
from indices.models import (
    AdjustmentIndex,
    AdjustmentIndexAlias,
    AdjustmentIndexRevision,
    AdjustmentIndexValue,
    IndexPublication,
)
from indices.seed import SERIES
from parsers.testing import pdf
from parsers_indices import reader

DATA = Path(__file__).resolve().parents[2] / "parsers_indices" / "tests" / "data" / "rodoviario"
TEST_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@pytest.fixture(autouse=True)
def _storage(settings):
    settings.STORAGES = TEST_STORAGES


def content(name):
    return (DATA / f"{name}.pdf").read_bytes()


def process(name):
    upload = jobs.store(f"{name}.pdf", content(name))
    jobs.drain()
    upload.publication.refresh_from_db()
    return upload.publication


def value(name, base, month):
    return AdjustmentIndexValue.objects.get(index__name=name, index__base_date=base, month=month).value


# ----------------------------------------------------------------------
# Cadastro
# ----------------------------------------------------------------------


@pytest.mark.slow
def test_seed_covers_every_label_of_the_real_files():
    known = {(alias, date(int(b[3:]), int(b[:2]), 1)) for _, b, _, aliases in SERIES for alias in aliases}
    keys = set()
    for path in sorted(DATA.glob("*.pdf")):
        keys |= {(v.key, v.base) for v in reader.read(path.read_bytes()).values}
    assert keys == known
    assert len(SERIES) == 33


@pytest.mark.django_db
def test_seed_migration():
    assert AdjustmentIndex.objects.count() == 33
    assert AdjustmentIndexAlias.objects.count() == 50  # as 57 grafias dos PDFs, normalizadas
    adp = AdjustmentIndex.objects.get(name="Asfalto Diluído de Petróleo (ADP)")
    assert adp.discontinued_after == date(2025, 11, 1)
    assert AdjustmentIndex.objects.filter(discontinued_after__isnull=True).count() == 22


# ----------------------------------------------------------------------
# Envio e fila
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_store_refuses_duplicates_and_non_pdfs():
    first = jobs.store("2024.pdf", content("2024"))
    again = jobs.store("copia.pdf", content("2024"))
    assert first.publication.status == IndexPublication.NA_FILA
    assert again.publication is None and "2024.pdf" in again.message
    assert jobs.store("notas.txt", b"x").message == "não é um PDF"


@pytest.mark.django_db
def test_zip_is_expanded():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("indices/2024.pdf", content("2024"))
        archive.writestr("indices/2025.pdf", content("2025"))
        archive.writestr("__MACOSX/indices/._2024.pdf", b"lixo")
        archive.writestr("indices/", b"")
    uploads = jobs.store_many("indices.zip", buffer.getvalue())
    assert [u.name for u in uploads] == ["2024.pdf", "2025.pdf"]
    assert IndexPublication.objects.count() == 2


@pytest.mark.django_db
def test_worker_registration_and_queue_status():
    assert workers.registered()["indices"] is jobs.drain
    jobs.store("2024.pdf", content("2024"))
    status = queue_status.describe()
    assert status.queued == 1 and status.next_up[0].label == "2024.pdf"


# ----------------------------------------------------------------------
# Gravação
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_process_real_file():
    publication = process("2025")

    assert publication.status == IndexPublication.GRAVADO, publication.summary
    assert publication.values_count == publication.new_values == 275
    assert (publication.first_month, publication.last_month) == (date(2025, 1, 1), date(2025, 12, 1))
    assert value("Terraplenagem", date(2000, 12, 1), date(2025, 12, 1)) > 0
    assert any("descontinuado" in issue["message"] for issue in publication.issues)


@pytest.mark.django_db
def test_overlap_is_unchanged_and_jumps_are_warned():
    process("2025")
    publication = process("2026-10")

    assert publication.status == IndexPublication.GRAVADO
    assert publication.revised_values == 0
    jumps = [i for i in publication.issues if "variação de" in i["message"]]
    assert any("abr/2026" in i["message"] for i in jumps)  # asfaltos em abril de 2026


@pytest.mark.django_db
def test_revision_is_recorded():
    process("2025")
    terraplenagem = AdjustmentIndex.objects.get(name="Terraplenagem", base_date=date(2000, 12, 1))
    row = AdjustmentIndexValue.objects.get(index=terraplenagem, month=date(2025, 6, 1))
    original = row.value
    row.value = Decimal("1.000")
    row.save()

    publication = IndexPublication.objects.get()
    assert jobs.enqueue(publication) is True
    jobs.drain()
    publication.refresh_from_db()

    assert publication.revised_values == 1 and publication.new_values == 0
    revision = AdjustmentIndexRevision.objects.get()
    assert (revision.old_value, revision.new_value) == (Decimal("1.000"), original)
    assert value("Terraplenagem", date(2000, 12, 1), date(2025, 6, 1)) == original


@pytest.mark.django_db
def test_unknown_label_refuses_the_whole_file():
    AdjustmentIndexAlias.objects.filter(normalized_label="DRENAGEM").delete()
    publication = process("2025")

    assert publication.status == IndexPublication.RECUSADO
    assert "Drenagem (dez/2000 = 100)" in publication.summary
    assert not AdjustmentIndexValue.objects.exists()


@pytest.mark.django_db
def test_reader_error_refuses_the_file():
    header = [(30, 100, "Descrição")] + [(x, 100, f"0{m}/24") for x, m in ((260, 1), (300, 2), (340, 3))]
    header += [(440, 96, "Variação no"), (448, 104, "mês")]
    row = [(30, 120, "Drenagem"), (200, 120, "dez/2000 = 100"), (260, 120, "100,000"), (300, 120, "101,000"),
           (340, 120, "102,000"), (440, 120, "9,000")]  # fmt: skip
    publication = jobs.store("ruim.pdf", pdf([header + row])).publication
    jobs.drain()
    publication.refresh_from_db()

    assert publication.status == IndexPublication.RECUSADO
    assert publication.issues[0]["severity"] == "error"
    assert not AdjustmentIndexValue.objects.exists()


@pytest.mark.django_db
def test_stale_publication_is_released():
    from django.utils import timezone

    publication = jobs.store("2024.pdf", content("2024")).publication
    IndexPublication.objects.filter(pk=publication.pk).update(
        status=IndexPublication.EM_ANDAMENTO, started_at=timezone.now() - jobs.STALE_AFTER * 2
    )
    assert jobs.release_stale() == 1
    publication.refresh_from_db()
    assert publication.status == IndexPublication.FALHA


# ----------------------------------------------------------------------
# Admin e API
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_admin_upload_and_pages(admin_client):
    url = reverse("admin:core_file_upload")
    assert f'value="indices"' in admin_client.get(url).content.decode()

    response = admin_client.post(url, {"kind": "indices", "files": [SimpleUploadedFile("2024.pdf", content("2024"))]})
    assert response.status_code == 302
    jobs.drain()
    publication = IndexPublication.objects.get()

    pages = [
        reverse("admin:indices_indexpublication_changelist"),
        reverse("admin:indices_indexpublication_change", args=[publication.pk]),
        reverse("admin:indices_adjustmentindex_changelist"),
        reverse("admin:indices_adjustmentindex_change", args=[AdjustmentIndex.objects.first().pk]),
        reverse("admin:indices_adjustmentindexvalue_changelist"),
        reverse("admin:indices_adjustmentindexrevision_changelist"),
        reverse("admin:workers_workerheartbeat_changelist"),
        reverse("admin:core_file_changelist"),
    ]
    for page in pages:
        assert admin_client.get(page).status_code == 200, page

    response = admin_client.post(
        reverse("admin:indices_indexpublication_changelist"),
        {"action": "reprocess", "_selected_action": [publication.pk]},
    )
    assert response.status_code == 302
    publication.refresh_from_db()
    assert publication.status == IndexPublication.NA_FILA


@pytest.mark.django_db
def test_api(client):
    process("2025")
    series = client.get("/indices-reajustamento/", {"name": "drenagem"}).json()
    rows = series["results"] if isinstance(series, dict) else series
    assert [s["name"] for s in rows] == ["Drenagem"]
    assert "DRENAGEM" in rows[0]["aliases"]

    values = client.get(
        "/indices-reajustamento-valores/",
        {"index": rows[0]["id"], "month_after": "2025-03-01", "month_before": "2025-05-01"},
    ).json()
    values = values["results"] if isinstance(values, dict) else values
    assert [v["month"] for v in values] == ["2025-03-01", "2025-04-01", "2025-05-01"]

    picked = client.get(
        "/indices-reajustamento-valores/",
        {"index": rows[0]["id"], "month__in": "2025-01-01,2025-12-01,2030-01-01"},
    ).json()
    picked = picked["results"] if isinstance(picked, dict) else picked
    assert [v["month"] for v in picked] == ["2025-01-01", "2025-12-01"]


@pytest.mark.django_db
def test_publications_leave_the_admin_index_and_files_show_the_status(admin_client):
    from core import uploads
    from core.models import File

    index = admin_client.get("/admin/indices/").content.decode()
    assert "Publicaç" not in index  # a lista de publicações saiu do índice do app
    admin_client.post(reverse("admin:core_file_upload"), {"kind": "indices", "files": [SimpleUploadedFile("2024.pdf", content("2024"))]})
    jobs.drain()
    record = File.objects.get()
    assert uploads.status(record).state == "Gravado"
    assert "Gravado" in admin_client.get(reverse("admin:core_file_changelist")).content.decode()
    assert uploads.reprocess(record) is True


@pytest.mark.django_db
def test_api_revisions_and_publications(client):
    publication = process("2025")
    row = AdjustmentIndexValue.objects.get(index__name="Drenagem", month=date(2025, 6, 1))
    original, row.value = row.value, Decimal("1.000")
    row.save()
    jobs.enqueue(publication)
    jobs.drain()

    revisions = client.get("/indices-reajustamento-revisoes/", {"name": "drenagem"}).json()
    revisions = revisions["results"] if isinstance(revisions, dict) else revisions
    assert [(r["name"], r["month"], r["old_value"], r["new_value"]) for r in revisions] == [
        ("Drenagem", "2025-06-01", "1.000", f"{original:.3f}")
    ]

    publications = client.get("/indices-reajustamento-publicacoes/", {"status": "OK"}).json()
    publications = publications["results"] if isinstance(publications, dict) else publications
    (item,) = publications
    assert item["file"]["original_name"] == "2025.pdf" and item["file"]["kind"] == "indices"
    assert (item["status_display"], item["values_count"], item["revised_values"]) == ("Gravado", 275, 1)
    assert item["first_month"] == "2025-01-01" and isinstance(item["issues"], list)


@pytest.mark.django_db
def test_api_root_lists_every_app(client):
    root = client.get("/", HTTP_ACCEPT="application/json").json()
    for name in ("arquivos-base", "validacoes-composicoes", "indices-reajustamento-publicacoes",
                 "precos-asfalticos-sicro-materiais"):  # fmt: skip
        assert name in root
