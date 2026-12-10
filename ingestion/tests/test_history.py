"""
Histórico de processamento: IngestionRun e IngestionIssue gravados a cada
processamento, inclusive na recusa, e o filtro "com problema" do admin.
"""

from __future__ import annotations

from dataclasses import replace
from unittest import mock

import pytest
from django.urls import reverse

from sicro.models import GenericItem
from ingestion.models import IngestionIssue, IngestionRun
from ingestion import pipeline
from ingestion.tests.test_pipeline import (
    SI_ROWS,
    analytic_rows,
    run_task,
    small_data_base,
    source_file,
    xlsx,
)
from ingestion.tests.test_upload import TEST_STORAGES

pytest.importorskip("python_calamine")


@pytest.mark.django_db
def test_successful_processing_is_recorded():
    sf = source_file("SI")
    pipeline.process(xlsx(SI_ROWS), sf)

    (run,) = IngestionRun.objects.all()
    assert (run.source_file, run.outcome, run.items, run.monetary_values, run.errors) == (sf, "OK", 2, 2, 0)
    assert run.finished_at is not None and "2 itens" in run.summary
    assert not run.issues.exists()


@pytest.mark.django_db
def test_refusal_is_recorded_with_item_and_location_and_history_is_kept():
    sf = source_file("MA", "NA")
    bad = xlsx([["M0799", "Isopor", "m³", 1], ["M0798", "Apoio de neoprene", "dm³", "R$ 5"]])

    with pytest.raises(pipeline.IngestionRefused):
        pipeline.process(bad, sf)
    pipeline.process(xlsx([["M0798", "Apoio de neoprene", "dm³", 5], ["M0799", "Isopor", "m³", 1]]), sf)

    refused, ok = IngestionRun.objects.order_by("pk")
    assert (refused.outcome, refused.errors, ok.outcome) == ("RE", 1, "OK")
    (issue,) = refused.issues.all()
    assert (issue.action, issue.item_kind, issue.code) == ("RE", "MA", "M0798")
    assert ", linha 2" in issue.location
    # O último processamento do arquivo não tem problema: nada fica "atual".
    assert not IngestionIssue.current().exists()


@pytest.mark.django_db
def test_skipped_compositions_are_recorded():
    an = small_data_base()
    parsed = pipeline.parse(xlsx(analytic_rows()), an)
    (good,) = parsed.compositions
    material = next(record for record in good.inputs if record.kind == "MA")
    bad = replace(good, code="1107892", description="Concreto", inputs=(replace(material, code="M9999"),))
    partial = replace(parsed, compositions=(good, bad), skip_bad_compositions=True)

    with mock.patch.object(pipeline, "parse", return_value=partial):
        pipeline.process(b"", an)

    run = IngestionRun.objects.get(source_file=an)
    assert (run.outcome, run.compositions, run.skipped_compositions) == ("PA", 1, 1)
    (issue,) = run.issues.filter(action="IG")
    assert (issue.item_kind, issue.code, issue.related_code) == ("CO", "1107892", "M9999")


@pytest.mark.django_db
def test_analytic_refused_for_missing_synthetics_is_recorded():
    an = source_file("AN")
    assert run_task(an, xlsx(analytic_rows())) is False

    run = IngestionRun.objects.get(source_file=an)
    assert run.outcome == "RE" and "faltam os sintéticos" in run.issues.get().message


@pytest.mark.django_db
def test_unexpected_failure_is_recorded():
    sf = source_file("SI")
    with mock.patch.object(pipeline, "ingest", side_effect=RuntimeError("falha simulada")):
        with pytest.raises(RuntimeError):
            pipeline.process(xlsx(SI_ROWS), sf)

    run = IngestionRun.objects.get()
    assert run.outcome == "FA" and "falha simulada" in run.summary


@pytest.mark.django_db
def test_admin_filters_items_with_problems(admin_client, settings):
    settings.STORAGES = TEST_STORAGES
    sf = source_file("SI")
    pipeline.process(xlsx(SI_ROWS), sf)
    run = IngestionRun.objects.create(source_file=sf, outcome="PA")
    IngestionIssue.objects.create(run=run, action="IG", item_kind="CO", code="0307731", message="composição 0307731 ignorada: teste")

    url = reverse("admin:sicro_genericitem_changelist")
    with_problem = admin_client.get(url, {"problemas": "sim"})
    without_problem = admin_client.get(url, {"problemas": "nao"})

    assert with_problem.status_code == 200
    assert [item.code for item in with_problem.context["cl"].result_list] == ["0307731"]
    assert [item.code for item in without_problem.context["cl"].result_list] == ["4011209"]

    item = GenericItem.objects.get(code="0307731")
    page = admin_client.get(reverse("admin:sicro_genericitem_change", args=[item.pk]))
    assert "composição 0307731 ignorada: teste" in page.content.decode()

    for name in ("ingestion_ingestionissue", "ingestion_ingestionrun", "sicro_sourcefile"):
        assert admin_client.get(reverse(f"admin:{name}_changelist")).status_code == 200
    assert admin_client.get(reverse("admin:sicro_sourcefile_change", args=[sf.pk])).status_code == 200
    issues = admin_client.get(reverse("admin:ingestion_ingestionissue_changelist"), {"run__id__exact": run.pk})
    assert issues.status_code == 200 and len(issues.context["cl"].result_list) == 1
