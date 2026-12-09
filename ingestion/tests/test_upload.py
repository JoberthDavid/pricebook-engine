"""
Envio de todos os arquivos de uma data-base de uma vez (fase 9b): o
plano (tudo ou nada) e a página do admin.
"""

from __future__ import annotations

import io
from datetime import date
from unittest import mock

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils.datastructures import MultiValueDict

from core.models import SourceFile
from ingestion import tasks, upload
from ingestion.forms import UF_CHOICES, DataBaseUploadForm
from ingestion.reference.cases import discover_cases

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
    workbook = openpyxl.Workbook()
    workbook.active.title = "Encargos"
    for row in (
        ["CGCIT", "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO"],
        ["Distrito Federal - Julho/2023"],
        ["Código", "Descrição", "Unid.", "Encargos Sociais (%)"],
    ):
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return SimpleUploadedFile("DF_07-2023_Encargos_Sociais.xlsx", buffer.getvalue())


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
        methodology="SC", uf="DF", type_system="ON", type_file="SI", data_base=DATA_BASE, source_file="x.xlsx"
    )
    existing = plan(real_files({"SI.xlsx"}))
    assert not existing.ok and "já existe para esta data-base" in existing.errors[0][1]


@pytest.mark.django_db
def test_unrecognized_and_non_xlsx_files():
    result = plan(
        [
            SimpleUploadedFile("notas.txt", b"texto"),
            SimpleUploadedFile("quebrado.xlsx", b"nao e zip"),
        ]
    )
    assert [problem for _, problem in result.errors] == [
        "só arquivos .xlsx são aceitos",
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
    url = reverse("admin:core_sourcefile_upload_data_base")

    page = admin_client.get(url)
    assert page.status_code == 200 and b"Enviar e processar" in page.content

    changelist = admin_client.get(reverse("admin:core_sourcefile_changelist"))
    assert url.encode() in changelist.content


@pytest.mark.django_db
def test_admin_upload_creates_files_and_enqueues_the_data_base(
    admin_client, settings, django_capture_on_commit_callbacks
):
    settings.STORAGES = TEST_STORAGES
    files = real_files({"SI.xlsx", "MA.xlsx", "MO-ON.xlsx"}) + [social_charges()]

    with mock.patch.object(tasks.process_data_base, "delay") as delay, django_capture_on_commit_callbacks(execute=True):
        response = admin_client.post(
            reverse("admin:core_sourcefile_upload_data_base"),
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
    assert all(f.source_file.name.endswith(".xlsx") for f in created)
    delay.assert_called_once_with("SC", "2023-07-01")
    text = response.content.decode()
    assert "3 arquivos enviados para SC DF 07/2023" in text
    assert "Ignorados: DF_07-2023_Encargos_Sociais.xlsx" in text


@pytest.mark.django_db
def test_admin_upload_with_problem_writes_nothing(admin_client, settings):
    settings.STORAGES = TEST_STORAGES
    files = real_files({"SI.xlsx"}) + [SimpleUploadedFile("quebrado.xlsx", b"nao e zip")]

    with mock.patch.object(tasks.process_data_base, "delay") as delay:
        response = admin_client.post(
            reverse("admin:core_sourcefile_upload_data_base"),
            {"methodology": "SC", "uf": "DF", "data_base": "07/2023", "files": files},
        )

    assert response.status_code == 200
    assert "Nenhum arquivo foi gravado" in response.content.decode()
    assert SourceFile.objects.count() == 0
    delay.assert_not_called()
