"""
Caminho novo de processamento (fase 5): parser + gravação.

A equivalência com o caminho antigo em arquivos reais é garantida pelo
teste de referência. Aqui ficam os comportamentos que a referência não
exercita: recusa de arquivo com erro, tudo ou nada, repetição, linhas
duplicadas e a chave por tipo de arquivo.
"""

from __future__ import annotations

import io
from datetime import date
from decimal import Decimal
from unittest import mock

import openpyxl
import pytest

from core.models import GenericDescription, GenericItem, MonetaryValue, SourceFile, Unit
from ingestion import pipeline, tasks
from ingestion.reference.runner import _FakeS3

pytest.importorskip("python_calamine")

DATA_BASE = date(2023, 7, 1)


def xlsx(rows) -> bytes:
    workbook = openpyxl.Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def source_file(type_file="SI", type_system="ON", name=None) -> SourceFile:
    return SourceFile.objects.create(
        methodology="SC",
        uf="DF",
        type_system=type_system,
        type_file=type_file,
        data_base=DATA_BASE,
        source_file=name or f"teste/{type_file}-{type_system}.xlsx",
    )


SI_ROWS = [
    ["Código", "Descrição do Serviço", "Unidade", "Custo Unitário"],
    ["0307731", "Aparelho de apoio", "dm³", 116.68],
    ["4011209", "Base de solo", "m³", 12.5],
]


def run_task(sf: SourceFile, content: bytes) -> bool:
    fake = _FakeS3({str(sf.source_file): content})
    with mock.patch.object(tasks.boto3, "client", return_value=fake):
        return tasks.process_file_in_background(sf.pk)


# ----------------------------------------------------------------------
# Gravação
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_synthetic_is_written_like_the_old_path():
    sf = source_file("SI")

    report = pipeline.process(xlsx(SI_ROWS), sf)

    assert (report.items, report.descriptions, report.monetary_values) == (2, 2, 2)
    item = GenericItem.objects.get(code="0307731")
    assert list(item.source_files.all()) == [sf]
    (description,) = item.descriptions.all()
    assert (description.description, description.group) == ("Aparelho de apoio", "CO")
    assert list(description.source_files.all()) == [sf]
    value = MonetaryValue.objects.get(generic_item=item)
    assert (value.monetary_value, value.classification, value.group, value.type_system) == (
        Decimal("116.6800"),
        "PC",
        "CO",
        "ON",
    )
    assert value.unit == Unit.objects.get(unit="dm³") and value.source_file == sf


@pytest.mark.django_db
def test_materials_are_recorded_with_system_na():
    sf = source_file("MA", "ON")
    pipeline.process(xlsx([["M0003", "Aço CA 25", "kg", 7.688]]), sf)

    value = MonetaryValue.objects.get(generic_item__code="M0003")
    assert (value.type_system, value.group, value.classification) == ("NA", "MA", "CT")


@pytest.mark.django_db
def test_shared_description_keeps_the_first_group():
    # "Concreto" é a descrição de uma composição e de um material em DF 07/2023.
    pipeline.process(xlsx([["1110000", "Concreto", "m³", 500]]), source_file("SI"))
    pipeline.process(xlsx([["M3504", "Concreto", "m³", 400]]), source_file("MA", "NA"))

    description = GenericDescription.objects.get(description="Concreto")
    assert description.group == "CO"
    assert sorted(item.code for item in description.generic_items.all()) == ["1110000", "M3504"]
    assert description.source_files.count() == 2


@pytest.mark.django_db
def test_duplicate_rows_keep_the_first_value():
    sf = source_file("SI")
    report = pipeline.process(
        xlsx(SI_ROWS[:2] + [["0307731", "Aparelho de apoio", "dm³", 999]]),
        sf,
    )

    assert len(report.warnings) == 1
    assert GenericItem.objects.count() == 1
    assert MonetaryValue.objects.get().monetary_value == Decimal("116.6800")


@pytest.mark.django_db
def test_processing_the_same_file_twice_changes_nothing():
    sf = source_file("SI")
    pipeline.process(xlsx(SI_ROWS), sf)
    counts = (GenericItem.objects.count(), GenericDescription.objects.count(), MonetaryValue.objects.count())

    pipeline.process(xlsx(SI_ROWS), sf)

    assert (GenericItem.objects.count(), GenericDescription.objects.count(), MonetaryValue.objects.count()) == counts


# ----------------------------------------------------------------------
# Recusa e tudo ou nada
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_file_with_errors_is_refused_and_nothing_is_written():
    sf = source_file("SI")
    rows = SI_ROWS + [["4011210", "Valor inválido", "m³", "R$ 5"]]

    with pytest.raises(pipeline.IngestionRefused) as refused:
        pipeline.process(xlsx(rows), sf)

    assert [issue.origin.row for issue in refused.value.issues] == [4]
    assert GenericItem.objects.count() == Unit.objects.count() == 0


@pytest.mark.django_db
def test_failure_in_the_middle_rolls_back_everything():
    sf = source_file("SI")
    with mock.patch.object(MonetaryValue.objects, "bulk_create", side_effect=RuntimeError("falha simulada")):
        with pytest.raises(RuntimeError):
            pipeline.process(xlsx(SI_ROWS), sf)

    assert GenericItem.objects.count() == GenericDescription.objects.count() == Unit.objects.count() == 0


# ----------------------------------------------------------------------
# Tarefa do Celery e chave por tipo de arquivo
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_task_uses_new_pipeline_and_sets_status(settings):
    settings.PRICEBOOK_NEW_PIPELINE = frozenset({"SI"})
    sf = source_file("SI")

    with mock.patch.object(tasks, "extract_text_from_xlsx_file") as old_path:
        assert run_task(sf, xlsx(SI_ROWS)) is True

    old_path.assert_not_called()
    sf.refresh_from_db()
    assert sf.status is True
    assert GenericItem.objects.count() == 2


@pytest.mark.django_db
def test_task_refuses_file_with_errors_and_keeps_status_false(settings):
    settings.PRICEBOOK_NEW_PIPELINE = frozenset({"SI"})
    sf = source_file("SI")

    assert run_task(sf, xlsx(SI_ROWS + [["ABC", "x", "un", 1]])) is False

    sf.refresh_from_db()
    assert sf.status is False
    assert GenericItem.objects.count() == 0


@pytest.mark.django_db
def test_task_uses_old_path_for_types_out_of_the_setting(settings):
    settings.PRICEBOOK_NEW_PIPELINE = frozenset()
    sf = source_file("SI")

    with mock.patch.object(tasks, "extract_text_from_xlsx_file") as old_path, mock.patch.object(
        pipeline, "process"
    ) as new_path:
        assert run_task(sf, xlsx(SI_ROWS)) is True

    old_path.assert_called_once()
    new_path.assert_not_called()


def test_default_setting_covers_the_synthetics():
    from django.conf import settings

    assert settings.PRICEBOOK_NEW_PIPELINE >= {"SI", "MA", "MO", "EQ"}
    assert "AN" not in settings.PRICEBOOK_NEW_PIPELINE
    assert settings.PRICEBOOK_READER == "calamine"
    assert pipeline.uses_new_pipeline("SI") and not pipeline.uses_new_pipeline("AN")
