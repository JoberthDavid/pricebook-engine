"""
Fila de processamento no banco (ingestion.jobs), o comando do worker e
as ações do admin que colocam arquivos na fila.
"""

from __future__ import annotations

from datetime import date, timedelta
from unittest import mock

import pytest
from django.core.management import call_command
from django.utils import timezone

from core.models import SourceFile
from ingestion import jobs
from ingestion.models import IngestionRun
from ingestion.admin import SourceFileAdmin
from ingestion.tests.test_ordering import DATA_BASE, make
from ingestion.tests.test_pipeline import SI_ROWS, xlsx


def outcomes():
    return [(run.source_file.type_file, run.outcome) for run in IngestionRun.objects.order_by("pk")]


# ----------------------------------------------------------------------
# Pedir processamento
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_enqueue_file_once():
    si = make("SI")
    run = jobs.enqueue_file(si)

    assert run.outcome == "NF" and run.started_at is None and run.queued_at is not None
    assert jobs.enqueue_file(si) is None  # já está na fila
    run.outcome = "AN"
    run.save()
    assert jobs.enqueue_file(si) is None  # em andamento
    run.outcome = "RE"
    run.save()
    assert jobs.enqueue_file(si) is not None  # terminou: pode pedir de novo


@pytest.mark.django_db
def test_enqueue_data_base_takes_pending_files_in_order():
    an, si, ma = make("AN"), make("SI"), make("MA", "NA")
    make("MO", status=True)  # já processado
    make("SI", data_base=date(2023, 8, 1))  # outra data-base

    runs = jobs.enqueue_data_base("SC", DATA_BASE)

    assert [run.source_file for run in runs] == [si, ma, an]
    assert jobs.enqueue_data_base("SC", DATA_BASE) == []


# ----------------------------------------------------------------------
# Escolher o próximo
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_claim_follows_processing_order_inside_the_data_base():
    jobs.enqueue_file(make("AN"))  # pedido antes dos sintéticos
    jobs.enqueue_file(make("SI"))

    first = jobs.claim_next()
    assert (first.source_file.type_file, first.outcome) == ("SI", "AN") and first.started_at is not None


@pytest.mark.django_db
def test_a_data_base_waits_for_its_running_item_and_others_go_on():
    jobs.enqueue_file(make("SI"))
    jobs.enqueue_file(make("MA", "NA"))
    jobs.enqueue_file(make("SI", data_base=date(2023, 8, 1)))

    first = jobs.claim_next()
    second = jobs.claim_next()

    assert first.source_file.data_base == DATA_BASE
    assert second.source_file.data_base == date(2023, 8, 1)  # julho está ocupado
    assert jobs.claim_next() is None  # MA de julho espera o SI terminar

    first.outcome = "OK"
    first.save()
    assert jobs.claim_next().source_file.type_file == "MA"


@pytest.mark.django_db
def test_oldest_data_base_is_served_first():
    jobs.enqueue_file(make("SI", data_base=date(2023, 8, 1)))
    jobs.enqueue_file(make("SI"))

    assert jobs.claim_next().source_file.data_base == date(2023, 8, 1)


@pytest.mark.django_db
def test_stale_running_item_is_marked_as_failure_and_frees_the_data_base():
    stuck = jobs.enqueue_file(make("SI"))
    jobs.enqueue_file(make("MA", "NA"))
    assert jobs.claim_next() == stuck

    later = timezone.now() + jobs.STALE_AFTER + timedelta(minutes=1)
    claimed = jobs.claim_next(now=later)

    stuck.refresh_from_db()
    assert stuck.outcome == "FA" and "interrompido" in stuck.summary
    assert stuck.issues.get().action == "RE"
    assert claimed.source_file.type_file == "MA"


# ----------------------------------------------------------------------
# Processar
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_run_job_writes_and_marks_the_file_as_processed():
    si = make("SI")
    jobs.enqueue_file(si)
    run = jobs.claim_next()

    with mock.patch.object(jobs, "read_content", return_value=xlsx(SI_ROWS)):
        assert jobs.run_job(run) is True

    run.refresh_from_db()
    si.refresh_from_db()
    assert (run.outcome, run.items, si.status) == ("OK", 2, True)
    assert run.started_at <= run.finished_at
    assert IngestionRun.objects.count() == 1  # o próprio item da fila vira o histórico


@pytest.mark.django_db
def test_analytic_without_synthetics_is_refused_without_reading_the_file():
    an = make("AN")
    jobs.enqueue_file(an)
    run = jobs.claim_next()

    with mock.patch.object(jobs, "read_content") as read:
        assert jobs.run_job(run) is False

    read.assert_not_called()
    run.refresh_from_db()
    assert run.outcome == "RE" and "faltam os sintéticos" in run.summary
    an.refresh_from_db()
    assert an.status is False


@pytest.mark.django_db
def test_storage_failure_is_recorded():
    jobs.enqueue_file(make("SI"))
    run = jobs.claim_next()

    with mock.patch.object(jobs, "read_content", side_effect=PermissionError("403 Forbidden")):
        assert jobs.run_job(run) is False

    run.refresh_from_db()
    assert run.outcome == "FA" and "403 Forbidden" in run.summary


@pytest.mark.django_db
def test_read_content_uses_the_storage(settings):
    from django.core.files.base import ContentFile

    from ingestion.tests.test_upload import TEST_STORAGES

    settings.STORAGES = TEST_STORAGES
    si = make("SI")
    si.source_file.save("SI.xlsx", ContentFile(b"conteudo"), save=True)

    assert jobs.read_content(si) == b"conteudo"


@pytest.mark.django_db
def test_drain_processes_the_whole_data_base_in_order():
    an, si = make("AN"), make("SI")
    jobs.enqueue_data_base("SC", DATA_BASE)

    with mock.patch.object(jobs, "read_content", return_value=xlsx(SI_ROWS)):
        assert jobs.drain() == 2

    # O SI foi gravado; o analítico foi processado depois dele e recusado
    # porque os outros sintéticos (MA, MO, EQ) não existem.
    assert outcomes() == [("SI", "OK"), ("AN", "RE")]
    si.refresh_from_db()
    an.refresh_from_db()
    assert (si.status, an.status) == (True, False)
    assert jobs.drain() == 0  # fila vazia


@pytest.mark.django_db
def test_drain_stops_between_items_when_asked():
    jobs.enqueue_file(make("SI"))
    jobs.enqueue_file(make("SI", data_base=date(2023, 8, 1)))
    processed = []

    with mock.patch.object(jobs, "read_content", return_value=xlsx(SI_ROWS)):
        assert jobs.drain(should_stop=lambda: len(processed) == 1 or processed.append(1)) == 1

    assert IngestionRun.objects.filter(outcome="NF").count() == 1


def test_ingestion_registers_its_drain_in_workers():
    import workers

    assert workers.registered()["ingestion"] is jobs.drain


@pytest.mark.django_db
def test_enqueue_notifies_workers_after_commit(django_capture_on_commit_callbacks):
    with mock.patch("workers.notify") as notify, django_capture_on_commit_callbacks(execute=True):
        jobs.enqueue_file(make("SI"))
    notify.assert_called_once_with()


@pytest.mark.django_db
def test_worker_command_once():
    jobs.enqueue_file(make("SI"))
    with mock.patch.object(jobs, "read_content", return_value=xlsx(SI_ROWS)):
        call_command("run_worker", "--once", "--no-heartbeat")
    assert outcomes() == [("SI", "OK")]


# ----------------------------------------------------------------------
# Ações do admin
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_admin_process_data_bases_enqueues_pending_files():
    make("SI")
    make("AN")
    make("SI", data_base=date(2023, 8, 1))
    admin = SourceFileAdmin(SourceFile, None)

    with mock.patch.object(admin, "message_user") as message:
        admin.process_data_bases(request=None, queryset=SourceFile.objects.all())

    assert sorted(outcomes()) == [("AN", "NF"), ("SI", "NF"), ("SI", "NF")]
    assert "SC 07/2023, SC 08/2023: 3 arquivo(s) colocado(s) na fila" in message.call_args.args[1]


@pytest.mark.django_db
def test_admin_process_file_enqueues_selected_pending_files():
    si, ma = make("SI"), make("MA", "NA")
    make("MO", status=True)
    jobs.enqueue_file(ma)
    admin = SourceFileAdmin(SourceFile, None)

    with mock.patch.object(admin, "message_user") as message:
        admin.process_file(request=None, queryset=SourceFile.objects.all())

    assert IngestionRun.objects.filter(source_file=si, outcome="NF").exists()
    text = message.call_args.args[1]
    assert "1 arquivo colocado na fila." in text and "1 já estava(m) na fila" in text


@pytest.mark.django_db
def test_admin_actions_without_selection():
    admin = SourceFileAdmin(SourceFile, None)
    with mock.patch.object(admin, "message_user") as message:
        admin.process_data_bases(request=None, queryset=SourceFile.objects.none())
        admin.process_file(request=None, queryset=SourceFile.objects.none())
    assert "Nenhum arquivo selecionado" in message.call_args_list[0].args[1]
    assert "Nenhum arquivo pendente" in message.call_args_list[1].args[1]
    assert not IngestionRun.objects.exists()


@pytest.mark.django_db
def test_admin_cancel_only_queued(admin_client):
    from django.urls import reverse

    queued = jobs.enqueue_file(make("SI"))
    running = jobs.enqueue_file(make("SI", data_base=date(2023, 8, 1)))
    IngestionRun.objects.filter(pk=running.pk).update(outcome="AN")

    admin_client.post(
        reverse("admin:ingestion_ingestionrun_changelist"),
        {"action": "cancel_queued", "_selected_action": [queued.pk, running.pk]},
    )

    queued.refresh_from_db()
    running.refresh_from_db()
    assert (queued.outcome, running.outcome) == ("CA", "AN")
    assert jobs.enqueue_file(queued.source_file) is not None  # cancelado: pode pedir de novo


@pytest.mark.django_db
def test_queue_status_for_the_dashboard():
    from django.urls import reverse

    from ingestion import queue_status

    jobs.enqueue_file(make("SI"))
    jobs.enqueue_file(make("MA", "NA"))
    jobs.claim_next()
    IngestionRun.objects.create(source_file=make("MO"), outcome="RE", finished_at=timezone.now(), summary="recusado")

    status = queue_status.describe()

    assert status.title == "Processamento de arquivos"
    assert (status.queued, len(status.running), status.failures_24h) == (1, 1, 1)
    assert status.running[0].state == "Em andamento"
    assert [item.detail for item in status.recent] == ["recusado"]
    assert status.url == reverse("admin:ingestion_ingestionrun_changelist")
