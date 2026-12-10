"""core: arquivos recebidos de todas as fontes."""

import pytest
from django.urls import reverse

from core import files
from core.models import File

MEMORY = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@pytest.fixture(autouse=True)
def _storage(settings):
    settings.STORAGES = MEMORY


def test_describe():
    details = files.describe(b"%PDF-1.4 x", "C:\\pasta\\indices.pdf")
    assert details["original_name"] == "indices.pdf"
    assert details["file_format"] == "pdf"
    assert details["size"] == 10
    assert files.detect_format(b"PK\x03\x04") == "xlsx"
    assert files.detect_format(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1") == "xls"
    assert files.detect_format(b"texto") == ""


@pytest.mark.django_db
def test_store_read_and_refuse_identical():
    first = files.store("anp", "uf.xlsx", b"PK\x03\x04abc")
    assert first.ok and first.file.kind == "anp"
    assert first.file.file.name.startswith("core/arquivos/anp/")
    assert files.read(first.file) == b"PK\x03\x04abc"

    again = files.store("indices", "outro.xlsx", b"PK\x03\x04abc")
    assert not again.ok and "uf.xlsx" in again.message
    assert File.objects.count() == 1


@pytest.mark.django_db
def test_admin(admin_client):
    files.store("anp", "uf.xlsx", b"PK\x03\x04abc")
    assert admin_client.get(reverse("admin:core_file_changelist")).status_code == 200
    assert admin_client.get(reverse("admin:core_file_change", args=[File.objects.get().pk])).status_code == 200


@pytest.mark.django_db
def test_uploads_registry_and_zip():
    from core import uploads

    assert {"sicro", "indices", "anp"} <= set(uploads.sources())
    outcome = uploads.receive("anp", [("ruim.zip", b"nada")])
    assert outcome.refused == [("ruim.zip", "zip corrompido")] and not outcome.queued
    outcome = uploads.receive("indices", [("notas.txt", b"x")])
    assert outcome.refused == [("notas.txt", "não é um PDF")]
