"""
Composições do analítico ignoradas por quantidade em branco
(ingestion.quantities) e a ação do admin que as recalcula pelo custo da linha.
"""

from __future__ import annotations

import itertools
from datetime import date, timedelta
from unittest import mock

import pytest
from django.utils import timezone

from core.models import File
from ingestion import jobs, quantities
from ingestion.admin import SourceFileAdmin
from ingestion.models import IngestionIssue, IngestionRun
from ingestion.tests.test_ordering import make
from sicro.models import SourceFile


_months = itertools.count(1)


def analytic(file_format="pdf", upload=True):
    """Um analítico (cada um numa data-base, pela restrição de unicidade)."""
    month = next(_months)
    sf = make("AN", data_base=date(2020, 1, 1) + timedelta(days=31 * month))
    if upload:
        sf.upload = File.objects.create(
            kind="sicro",
            file=f"x{month}.{file_format}",
            original_name=f"AN{month}.{file_format}",
            sha256=f"{month:064d}",
            file_format=file_format,
        )
        sf.save()
    return sf


def finished_run(sf, *messages):
    run = IngestionRun.objects.create(source_file=sf, outcome="PA", finished_at=timezone.now())
    for message in messages:
        IngestionIssue.objects.create(run=run, action="IG", item_kind="CO", code=message[12:19], message=message)
    return run


def ignored(composition, noun, code, tail=""):
    return (
        f"composição {composition} ignorada: composição {composition}, {noun} {code}: coluna 'quantidade' vazia{tail}"
    )


MESSAGES = [
    ignored("0307731", "mão de obra", "P9821"),
    ignored("0307731", "material", "M0786"),
    ignored("0606437", "equipamento", "E9740"),
    ignored("2003560", "atividade auxiliar", "2003372"),
    ignored("2003868", "material", "M1", "; tentativa de calcular pelo custo da linha falhou: custo unitário zero"),
    "composição 2809219 ignorada: composição 2809219, material M2: coluna 'unidade' vazia",
]


@pytest.mark.django_db
def test_candidates_from_the_last_finished_run():
    sf = analytic()
    finished_run(sf, ignored("9999999", "material", "M9"))  # superado
    run = finished_run(sf, *MESSAGES)
    IngestionRun.objects.create(source_file=sf, outcome="NF")  # na fila: não conta

    found = quantities.candidates(sf)

    assert found.run == run
    assert found.compositions == {
        "0307731": ["mão de obra P9821", "material M0786"],
        "2003560": ["atividade auxiliar 2003372"],
    }
    assert found.lines == 3
    assert found.equipment_only == {"0606437"}


@pytest.mark.django_db
def test_candidates_without_runs():
    found = quantities.candidates(analytic())
    assert found.run is None and found.compositions == {} and found.lines == 0


@pytest.mark.django_db
def test_eligible():
    assert quantities.eligible(analytic()) is None
    assert "não é PDF" in quantities.eligible(analytic("xlsx"))
    assert "não é o analítico" in quantities.eligible(make("SI"))
    assert "sem o arquivo" in quantities.eligible(analytic(upload=False))


@pytest.mark.django_db
def test_enqueue_with_the_flag():
    sf = analytic()
    run = quantities.retry(sf)
    assert run.derive_missing_quantity is True and run.outcome == "NF"
    assert jobs.enqueue_file(sf) is None  # já está na fila
    assert jobs.enqueue_file(analytic("xlsx")).derive_missing_quantity is False


def call_action(queryset):
    admin = SourceFileAdmin(SourceFile, None)
    with mock.patch.object(admin, "message_user") as message:
        admin.retry_missing_quantities(request=None, queryset=queryset)
    return [call.args[1] for call in message.call_args_list]


@pytest.mark.django_db
def test_admin_action_enqueues_with_the_flag():
    sf = analytic()
    finished_run(sf, *MESSAGES)

    (text,) = call_action(SourceFile.objects.filter(pk=sf.pk))

    assert "2 composição(ões) (3 linha(s))" in text and "0307731, 2003560." in text
    queued = IngestionRun.objects.get(source_file=sf, outcome="NF")
    assert queued.derive_missing_quantity is True

    (again,) = call_action(SourceFile.objects.filter(pk=sf.pk))
    assert "já está na fila" in again


@pytest.mark.django_db
def test_admin_action_nothing_to_do():
    only_equipment = analytic()
    finished_run(only_equipment, ignored("0606437", "equipamento", "E9740"))
    xlsx = analytic("xlsx")
    si = make("SI")

    texts = call_action(SourceFile.objects.filter(pk__in=[only_equipment.pk, xlsx.pk, si.pk]).order_by("pk"))

    assert "nenhuma composição" in texts[0] and "1 composição(ões) ignorada(s) por quantidade em branco de equipamento" in texts[0]
    assert "não é PDF" in texts[1]
    assert "não é o analítico" in texts[2]
    assert not IngestionRun.objects.filter(outcome="NF").exists()
