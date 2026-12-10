"""App workers: registro de drenagens, aviso ao backend e o backend de polling."""

from __future__ import annotations

from unittest import mock

import pytest

import workers
from workers import registry
from workers.backends import get_backend
from workers.backends.polling import PollingBackend


@pytest.fixture
def only(monkeypatch):
    """Substitui as drenagens registradas (as do projeto) pelas do teste."""
    drains: dict = {}
    monkeypatch.setattr(registry, "_drains", drains)
    return drains


def test_register_and_drain_all_in_order(only):
    calls = []
    workers.register("a", lambda should_stop: calls.append("a") or 2)
    workers.register("b", lambda should_stop: calls.append("b") or 1)

    assert workers.drain_all() == 3
    assert calls == ["a", "b"]
    assert list(workers.registered()) == ["a", "b"]


def test_register_twice_with_another_function_is_an_error(only):
    def first(should_stop):
        return 0

    workers.register("a", first)
    workers.register("a", first)  # o mesmo: tudo bem (ready() pode rodar de novo)
    with pytest.raises(ValueError, match="já existe"):
        workers.register("a", lambda should_stop: 0)


def test_a_broken_drain_does_not_stop_the_others(only, caplog):
    def broken(should_stop):
        raise RuntimeError("defeito")

    workers.register("quebrada", broken)
    workers.register("boa", lambda should_stop: 1)

    assert workers.drain_all() == 1
    assert "drenagem 'quebrada' falhou" in caplog.text


def test_drain_all_respects_stop(only):
    workers.register("a", lambda should_stop: 1)
    assert workers.drain_all(should_stop=lambda: True) == 0


def test_polling_runs_until_there_is_nothing_with_once(only):
    pending = [3]

    def drain(should_stop):
        done, pending[0] = pending[0], 0
        return done

    workers.register("fila", drain)
    sleeps = []
    assert PollingBackend().run(once=True, sleep=sleeps.append) == 3
    assert sleeps == []  # com --once, não espera


def test_polling_sleeps_when_idle_and_stops_when_asked(only):
    workers.register("fila", lambda should_stop: 0)
    sleeps = []
    done = PollingBackend().run(interval=7, should_stop=lambda: len(sleeps) >= 2, sleep=sleeps.append)
    assert (done, sleeps) == (0, [7, 7])


def test_polling_notify_does_nothing():
    assert PollingBackend().notify() is None


class FakeBackend:
    notified = 0

    def notify(self):
        FakeBackend.notified += 1

    def run(self, *, once, interval, should_stop):
        return 0


def test_backend_comes_from_settings(settings):
    assert isinstance(get_backend(), PollingBackend)

    settings.WORKERS_BACKEND = "workers.tests.test_workers.FakeBackend"
    workers.notify()
    assert isinstance(get_backend(), FakeBackend) and FakeBackend.notified == 1


def test_worker_command_uses_the_backend(settings, capsys):
    from django.core.management import call_command

    settings.WORKERS_BACKEND = "workers.tests.test_workers.FakeBackend"
    with mock.patch.object(FakeBackend, "run", return_value=5) as run:
        call_command("run_worker", "--once", "--interval", "2", "--no-heartbeat")

    assert run.call_args.kwargs["once"] is True and run.call_args.kwargs["interval"] == 2
    assert "5 item(ns) processado(s)" in capsys.readouterr().out


# ----------------------------------------------------------------------
# Situação das filas, sinal de vida e a tela "Filas de processamento"
# ----------------------------------------------------------------------


def test_register_with_status(only, monkeypatch):
    monkeypatch.setattr(registry, "_statuses", {})

    def describe():
        return workers.QueueStatus(title="Fila A", queued=2)

    workers.register("a", lambda should_stop: 0, status=describe)

    assert workers.statuses() == {"a": describe}
    registry.unregister("a")
    assert workers.statuses() == {}


@pytest.mark.django_db
def test_heartbeat_marks_the_worker_alive_and_forgets_it():
    from datetime import timedelta

    from django.utils import timezone

    from workers import heartbeat
    from workers.models import WorkerHeartbeat

    started = timezone.now()
    heartbeat.beat("maquina:123", "PollingBackend", started)
    heartbeat.beat("maquina:123", "PollingBackend", started)  # atualiza, não duplica

    (row,) = WorkerHeartbeat.objects.all()
    assert (row.hostname, row.pid, row.backend) == ("maquina", 123, "PollingBackend")
    assert list(heartbeat.alive()) == [row]
    assert list(heartbeat.alive(now=timezone.now() + heartbeat.ALIVE_FOR + timedelta(seconds=1))) == []

    heartbeat.forget("maquina:123")
    assert not WorkerHeartbeat.objects.exists()


@pytest.mark.django_db
def test_heartbeat_thread_beats_and_cleans_up_on_stop():
    from workers.heartbeat import HeartbeatThread
    from workers.models import WorkerHeartbeat

    thread = HeartbeatThread("PollingBackend", interval=0.05)
    with mock.patch("workers.heartbeat.beat") as beat, mock.patch("workers.heartbeat.forget") as forget:
        thread.start()
        thread._stop_event.wait(0.2)
        thread.stop()

    assert beat.call_count >= 1
    forget.assert_called_once_with(thread.identifier)
    assert not thread.is_alive()
    assert not WorkerHeartbeat.objects.exists()


@pytest.fixture
def admin_page(admin_client, settings):
    from ingestion.tests.test_upload import TEST_STORAGES

    settings.STORAGES = TEST_STORAGES
    return admin_client


@pytest.mark.django_db
def test_dashboard_shows_workers_and_queues(admin_page, monkeypatch):
    from datetime import timedelta

    from django.urls import reverse
    from django.utils import timezone

    from workers import heartbeat

    def broken():
        raise RuntimeError("tabela sumiu")

    def describe():
        return workers.QueueStatus(
            title="Fila de teste",
            queued=3,
            running=(workers.QueueItem("arquivo SI", "Em andamento", "10/100 (10%)", "/x/", "10/12/2026 08:00"),),
            next_up=(workers.QueueItem("arquivo AN", "Na fila"),),
            failures_24h=1,
            notes=("Uma nota.",),
        )

    monkeypatch.setattr(registry, "_statuses", {"teste": describe, "quebrada": broken})
    now = timezone.now()
    heartbeat.beat("vivo:1", "PollingBackend", now)
    heartbeat.beat("parado:2", "PollingBackend", now)
    from workers.models import WorkerHeartbeat

    WorkerHeartbeat.objects.filter(worker_id="parado:2").update(last_seen=now - timedelta(minutes=5))

    page = admin_page.get(reverse("admin:workers_workerheartbeat_changelist"))

    assert page.status_code == 200
    text = page.content.decode()
    assert "Filas de processamento" in text and "Há worker rodando" in text
    assert "vivo:1" in text and "parado:2" in text and "rodando" in text and "parado" in text
    assert "Fila de teste" in text and "<strong>3</strong> na fila" in text
    assert "10/100 (10%)" in text and "arquivo AN" in text and "Uma nota." in text
    assert "Não foi possível ler esta fila: RuntimeError: tabela sumiu" in text


@pytest.mark.django_db
def test_dashboard_warns_when_no_worker_is_running(admin_page, monkeypatch):
    from django.urls import reverse

    monkeypatch.setattr(registry, "_statuses", {})
    text = admin_page.get(reverse("admin:workers_workerheartbeat_changelist")).content.decode()
    assert "Nenhum worker rodando" in text and "Nenhuma fila registrada" in text


def test_project_queues_are_described():
    """O ingestion e o validations registram a descrição das suas filas."""
    assert {"ingestion", "validations"} <= set(workers.statuses())
