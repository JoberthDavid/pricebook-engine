"""
Envio de todos os arquivos de uma data-base de uma vez (fase 9b): o
plano (tudo ou nada) e a página do admin.
"""

from __future__ import annotations

import hashlib
from datetime import date
from unittest import mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils.datastructures import MultiValueDict

from core import files as core_files
from sicro.models import SourceFile
from ingestion.models import IngestionRun
from ingestion import upload
from ingestion.forms import UF_CHOICES, DataBaseUploadForm
from ingestion.reference.cases import discover_cases
from parsers.testing import xlsx as make_xlsx

pytest.importorskip("python_calamine")

CASE = next(case for case in discover_cases() if case.name == "df-2023-07")
DATA_BASE = date(2023, 7, 1)

TEST_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def real_files(names=None) -> list[SimpleUploadedFile]:
    files = []
    for reference_file in CASE.files:
        if names is None or reference_file.file in names:
            path = CASE.locate(reference_file)
            files.append(SimpleUploadedFile(f"DF_07-2023_{path.name}", path.read_bytes()))
    return files


def social_charges() -> SimpleUploadedFile:
    rows = [
        ["CGCIT", "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO"],
        ["Distrito Federal - Julho/2023"],
        ["Código", "Descrição", "Unid.", "Encargos Sociais (%)"],
    ]
    return SimpleUploadedFile("DF_07-2023_Encargos_Sociais.xlsx", make_xlsx(rows, sheet="Encargos"))


def plan(files, uf="DF", data_base=DATA_BASE):
    return upload.plan_upload(files, methodology="SC", uf=uf, data_base=data_base)


# ----------------------------------------------------------------------
# Plano
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_whole_data_base_is_planned_like_the_reference_manifest():
    result = plan(real_files() + [social_charges()])

    assert result.ok, result.errors
    planned = sorted((p.identification.type_file, p.identification.type_system) for p in result.to_create)
    expected = sorted((f.type_file, f.type_system) for f in CASE.files)
    assert planned == expected
    assert [name for name, _ in result.ignored] == ["DF_07-2023_Encargos_Sociais.xlsx"]


@pytest.mark.django_db
def test_wrong_uf_or_data_base_refuses_everything():
    files = real_files({"SI.xlsx", "MA.xlsx"})

    wrong_uf = plan(files, uf="GO")
    assert not wrong_uf.ok and len(wrong_uf.errors) == 2
    assert "UF DF no cabeçalho, mas foi informada GO" in wrong_uf.errors[0][1]

    wrong_month = plan(real_files({"SI.xlsx"}), data_base=date(2023, 8, 1))
    assert "data-base 07/2023 no cabeçalho, mas foi informada 08/2023" in wrong_month.errors[0][1]


@pytest.mark.django_db
def test_repeated_in_upload_or_already_in_database():
    repeated = plan(real_files({"SI.xlsx"}) + real_files({"SI.xlsx"}))
    assert not repeated.ok and "repetido no envio" in repeated.errors[0][1]

    SourceFile.objects.create(
        methodology="SC", uf="DF", type_system="ON", type_file="SI", data_base=DATA_BASE
    )
    existing = plan(real_files({"SI.xlsx"}))
    assert not existing.ok and "já existe para esta UF e data-base" in existing.errors[0][1]

    # Outra UF no mesmo mês: os sintéticos entram.
    other_uf = SourceFile.objects.filter(type_file="SI").update(uf="GO")
    assert other_uf == 1 and plan(real_files({"SI.xlsx"})).ok


@pytest.mark.django_db
def test_analytic_is_ignored_when_the_month_structure_already_exists():
    """O analítico é a estrutura do mês, igual em todas as UFs: entra uma vez só."""
    existing = SourceFile.objects.create(
        methodology="SC", uf="GO", type_system="DS", type_file="AN", data_base=DATA_BASE
    )
    result = plan(real_files({"SI.xlsx", "AN.xlsx"}))

    assert result.ok, result.errors
    assert [p.identification.type_file for p in result.to_create] == ["SI"]
    assert result.ignored == [("DF_07-2023_AN.xlsx", f"a estrutura do mês já foi ingerida ({existing})")]


@pytest.mark.django_db
def test_second_analytic_in_the_same_upload_is_ignored():
    (an,) = real_files({"AN.xlsx"})
    an.seek(0)
    copy = SimpleUploadedFile("DF_07-2023_AN-copia.xlsx", an.read())

    result = plan(real_files({"AN.xlsx"}) + [copy])

    assert [p.name for p in result.to_create] == ["DF_07-2023_AN.xlsx"]
    assert result.ignored == [("DF_07-2023_AN-copia.xlsx", "a estrutura do mês já está neste envio (DF_07-2023_AN.xlsx)")]


@pytest.mark.django_db
def test_identical_content_already_sent_is_refused(settings):
    settings.STORAGES = TEST_STORAGES
    (si,) = real_files({"SI.xlsx"})
    si.seek(0)
    sent = core_files.store("sicro", "qualquer.xlsx", si.read()).file
    SourceFile.objects.create(
        methodology="SC", uf="DF", type_system="ON", type_file="SI", data_base=date(2023, 8, 1), upload=sent
    )

    result = plan(real_files({"SI.xlsx"}))

    assert not result.ok
    assert result.errors == [("DF_07-2023_SI.xlsx", f"conteúdo idêntico ao de {sent} (já enviado)")]


def test_describe():
    assert upload.describe(b"%PDF-1.4 ...", "C:\\pasta\\SI.pdf") == {
        "original_name": "SI.pdf",
        "sha256": hashlib.sha256(b"%PDF-1.4 ...").hexdigest(),
        "file_format": "pdf",
        "size": 12,
    }


@pytest.mark.django_db
def test_admin_single_file_form_fills_details_and_refuses_identical(admin_client, settings):
    settings.STORAGES = TEST_STORAGES
    content = CASE.locate(next(f for f in CASE.files if f.file == "SI.xlsx")).read_bytes()
    data = {
        "methodology": "SC", "uf": "DF", "type_system": "ON", "type_file": "SI", "data_base": "2023-07-01",
        # Formulário do inline do histórico (vazio).
        "ingestion_runs-TOTAL_FORMS": "0", "ingestion_runs-INITIAL_FORMS": "0",
        "ingestion_runs-MIN_NUM_FORMS": "0", "ingestion_runs-MAX_NUM_FORMS": "1000",
    }  # fmt: skip
    url = reverse("admin:sicro_sourcefile_add")

    response = admin_client.post(url, {**data, "arquivo": SimpleUploadedFile("SI.xlsx", content)})
    assert response.status_code == 302, response.content.decode()[:2000]
    created = SourceFile.objects.get()
    assert (created.original_name, created.file_format) == ("SI.xlsx", "xlsx") and len(created.sha256) == 64

    again = admin_client.post(
        url, {**data, "data_base": "2023-08-01", "arquivo": SimpleUploadedFile("SI.xlsx", content)}
    )
    assert again.status_code == 200 and "Conteúdo idêntico" in again.content.decode()
    assert SourceFile.objects.count() == 1


@pytest.mark.django_db
def test_unrecognized_and_non_xlsx_files():
    result = plan(
        [
            SimpleUploadedFile("notas.txt", b"texto"),
            SimpleUploadedFile("quebrado.xlsx", b"nao e zip"),
        ]
    )
    assert [problem for _, problem in result.errors] == [
        "só arquivos .xlsx e .pdf são aceitos",
        result.errors[1][1],
    ]
    assert "não foi possível ler" in result.errors[1][1]


@pytest.mark.django_db
def test_only_ignored_files_is_an_error():
    result = plan([social_charges()])
    assert not result.ok and result.errors == [("", "nenhum arquivo para processar")]


# ----------------------------------------------------------------------
# Formulário
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [("07/2023", date(2023, 7, 1)), ("2023-07", date(2023, 7, 1)), (" 1/2024 ", date(2024, 1, 1))],
)
def test_month_field(text, expected):
    form = DataBaseUploadForm(
        {"methodology": "SC", "uf": "DF", "data_base": text}, MultiValueDict({"files": real_files({"MA.xlsx"})})
    )
    assert form.is_valid(), form.errors
    assert form.cleaned_data["data_base"] == expected


@pytest.mark.parametrize("text", ["2023", "13/2023", "julho"])
def test_month_field_errors(text):
    form = DataBaseUploadForm(
        {"methodology": "SC", "uf": "DF", "data_base": text}, MultiValueDict({"files": real_files({"MA.xlsx"})})
    )
    assert not form.is_valid() and "data_base" in form.errors


def test_acre_label_is_fixed_in_the_form():
    assert UF_CHOICES[0] == ("AC", "ACRE")


# ----------------------------------------------------------------------
# Página do admin
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_admin_page_and_link(admin_client, settings):
    settings.STORAGES = TEST_STORAGES
    url = reverse("admin:sicro_sourcefile_upload_data_base")

    page = admin_client.get(url)
    assert page.status_code == 200 and b"Enviar e processar" in page.content

    changelist = admin_client.get(reverse("admin:sicro_sourcefile_changelist"))
    assert url.encode() in changelist.content


@pytest.mark.django_db
def test_admin_upload_creates_files_and_enqueues_the_data_base(
    admin_client, settings, django_capture_on_commit_callbacks
):
    settings.STORAGES = TEST_STORAGES
    files = real_files({"SI.xlsx", "MA.xlsx", "MO-ON.xlsx"}) + [social_charges()]

    with django_capture_on_commit_callbacks(execute=True):
        response = admin_client.post(
            reverse("admin:sicro_sourcefile_upload_data_base"),
            {"methodology": "SC", "uf": "DF", "data_base": "07/2023", "files": files},
            follow=True,
        )

    assert response.status_code == 200
    created = SourceFile.objects.order_by("type_file")
    assert [(f.type_file, f.type_system, f.uf, f.data_base, f.status) for f in created] == [
        ("MA", "NA", "DF", DATA_BASE, False),
        ("MO", "ON", "DF", DATA_BASE, False),
        ("SI", "ON", "DF", DATA_BASE, False),
    ]
    assert all(f.upload.file.name.endswith(".xlsx") and f.upload.kind == "sicro" for f in created)
    # Dados do envio guardados no SourceFile.
    si = SourceFile.objects.get(type_file="SI")
    content = CASE.locate(next(f for f in CASE.files if f.file == "SI.xlsx")).read_bytes()
    assert (si.original_name, si.file_format, si.sha256) == (
        "DF_07-2023_SI.xlsx",
        "xlsx",
        hashlib.sha256(content).hexdigest(),
    )
    assert si.uploaded_at is not None
    # Os três arquivos entram na fila, na ordem de processamento.
    queue = IngestionRun.objects.order_by("pk")
    assert [(run.source_file.type_file, run.outcome) for run in queue] == [("SI", "NF"), ("MA", "NF"), ("MO", "NF")]
    text = response.content.decode()
    assert "3 arquivos enviados para SC DF 07/2023 e colocados na fila de processamento" in text
    assert "Ignorados: DF_07-2023_Encargos_Sociais.xlsx" in text


@pytest.mark.django_db
def test_admin_upload_with_problem_writes_nothing(admin_client, settings):
    settings.STORAGES = TEST_STORAGES
    files = real_files({"SI.xlsx"}) + [SimpleUploadedFile("quebrado.xlsx", b"nao e zip")]

    response = admin_client.post(
        reverse("admin:sicro_sourcefile_upload_data_base"),
        {"methodology": "SC", "uf": "DF", "data_base": "07/2023", "files": files},
    )

    assert response.status_code == 200
    assert "Nenhum arquivo foi gravado" in response.content.decode()
    assert SourceFile.objects.count() == IngestionRun.objects.count() == 0
