"""
Ordem por data-base, trava, verificação no analítico e ação do admin
(fase 9a de docs/arquitetura-parser.md).
"""

from __future__ import annotations

from datetime import date
from unittest import mock

import pytest
import redis

from core.models import SourceFile
from ingestion import locks, ordering, tasks
from ingestion.admin import SourceFileAdmin

DATA_BASE = date(2023, 7, 1)


def make(type_file, type_system="ON", status=False, data_base=DATA_BASE, methodology="SC"):
    return SourceFile.objects.create(
        methodology=methodology,
        uf="DF",
        type_system=type_system,
        type_file=type_file,
        data_base=data_base,
        status=status,
        source_file=f"teste/{methodology}-{data_base}-{type_file}-{type_system}.xlsx",
    )


class FakeLock:
    def __init__(self, acquired=True):
        self.acquired = acquired
        self.released = False

    def acquire(self):
        return self.acquired

    def release(self):
        self.released = True


class FakeRedis:
    def __init__(self, lock):
        self._lock = lock
        self.names = []

    def lock(self, name, timeout, blocking):
        assert blocking is False and timeout == locks.LOCK_TIMEOUT
        self.names.append(name)
        return self._lock


# ----------------------------------------------------------------------
# Ordem
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_pending_files_put_synthetics_before_analytic():
    # Criados fora de ordem, como num upload qualquer.
    an = make("AN")
    eq_ds = make("EQ", "DS")
    si = make("SI")
    mo_ds = make("MO", "DS")
    ma = make("MA", "NA")
    eq_on = make("EQ", "ON")
    mo_on = make("MO", "ON")
    make("MA", "ON", status=True)  # já processado: fica de fora
    make("SI", data_base=date(2023, 8, 1))  # outra data-base
    make("SI", methodology="SN")  # outra metodologia

    assert ordering.pending_files("SC", DATA_BASE) == [si, ma, mo_on, mo_ds, eq_on, eq_ds, an]


@pytest.mark.django_db
def test_missing_synthetics():
    an = make("AN")
    assert ordering.missing_synthetics(an) == ["SI", "MA", "MO", "EQ"]

    make("SI", status=True)
    make("MA", "NA", status=True)
    make("MO", status=False)  # enviado, mas não processado
    assert ordering.missing_synthetics(an) == ["MO", "EQ"]

    SourceFile.objects.filter(type_file="MO").update(status=True)
    make("EQ", "DS", status=True)
    assert ordering.missing_synthetics(an) == []


# ----------------------------------------------------------------------
# Verificação no analítico
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_analytic_is_refused_without_processed_synthetics():
    an = make("AN")
    with mock.patch.object(tasks.boto3, "client") as s3:
        assert tasks.process_file_in_background(an.pk) is False
    s3.assert_not_called()
    an.refresh_from_db()
    assert an.status is False


# ----------------------------------------------------------------------
# Trava
# ----------------------------------------------------------------------


def test_lock_name():
    assert locks.lock_name("SC", DATA_BASE) == "pricebook:SC:2023-07-01"


def test_lock_is_acquired_and_released():
    lock = FakeLock()
    client = FakeRedis(lock)
    with mock.patch.object(locks, "_client", return_value=client):
        with locks.data_base_lock("SC", DATA_BASE):
            assert not lock.released
    assert lock.released and client.names == ["pricebook:SC:2023-07-01"]


def test_busy_data_base():
    with mock.patch.object(locks, "_client", return_value=FakeRedis(FakeLock(acquired=False))):
        with pytest.raises(locks.DataBaseBusy, match="07/2023"):
            with locks.data_base_lock("SC", DATA_BASE):
                pass


def test_expired_lock_is_not_an_error():
    lock = FakeLock()
    lock.release = mock.Mock(side_effect=redis.exceptions.LockError("expirou"))
    with mock.patch.object(locks, "_client", return_value=FakeRedis(lock)):
        with locks.data_base_lock("SC", DATA_BASE):
            pass


# ----------------------------------------------------------------------
# Tarefa da data-base
# ----------------------------------------------------------------------


@pytest.fixture
def free_lock():
    with mock.patch.object(locks, "_client", return_value=FakeRedis(FakeLock())):
        yield


@pytest.mark.django_db
def test_process_data_base_runs_in_order(free_lock):
    an, si, ma = make("AN"), make("SI"), make("MA", "NA")
    calls = []

    def fake(pk):
        calls.append(pk)
        return True

    with mock.patch.object(tasks, "process_file_in_background", side_effect=fake):
        summary = tasks.process_data_base("SC", "2023-07-01")

    assert calls == [si.pk, ma.pk, an.pk]
    assert summary == {
        "methodology": "SC",
        "data_base": "2023-07-01",
        "processed": [si.pk, ma.pk, an.pk],
        "failed": None,
        "busy": False,
    }


@pytest.mark.django_db
def test_process_data_base_stops_at_first_failure(free_lock):
    an, si, ma = make("AN"), make("SI"), make("MA", "NA")
    results = {si.pk: True, ma.pk: False}

    with mock.patch.object(tasks, "process_file_in_background", side_effect=lambda pk: results[pk]) as task:
        summary = tasks.process_data_base("SC", "2023-07-01")

    assert [c.args[0] for c in task.call_args_list] == [si.pk, ma.pk]
    assert summary["processed"] == [si.pk] and summary["failed"] == ma.pk
    assert an.pk not in summary["processed"]


@pytest.mark.django_db
def test_process_data_base_stops_on_exception(free_lock):
    si, ma = make("SI"), make("MA", "NA")

    def explode(pk):
        if pk == si.pk:
            raise RuntimeError("falha do caminho antigo")
        return True

    with mock.patch.object(tasks, "process_file_in_background", side_effect=explode):
        summary = tasks.process_data_base("SC", "2023-07-01")

    assert summary["failed"] == si.pk and summary["processed"] == []
    assert ma.pk not in summary["processed"]


@pytest.mark.django_db
def test_process_data_base_when_busy():
    make("SI")
    with mock.patch.object(locks, "_client", return_value=FakeRedis(FakeLock(acquired=False))), mock.patch.object(
        tasks, "process_file_in_background"
    ) as task:
        summary = tasks.process_data_base("SC", "2023-07-01")

    task.assert_not_called()
    assert summary["busy"] is True and summary["processed"] == []


# ----------------------------------------------------------------------
# Ação do admin
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_admin_action_enqueues_one_task_per_data_base():
    make("SI")
    make("AN")
    make("SI", data_base=date(2023, 8, 1))
    admin = SourceFileAdmin(SourceFile, None)

    with mock.patch.object(tasks.process_data_base, "delay") as delay, mock.patch.object(admin, "message_user") as message:
        admin.process_data_bases(request=None, queryset=SourceFile.objects.all())

    assert [c.args for c in delay.call_args_list] == [("SC", "2023-07-01"), ("SC", "2023-08-01")]
    assert "SC 07/2023, SC 08/2023" in message.call_args.args[1]


@pytest.mark.django_db
def test_admin_action_without_selection():
    admin = SourceFileAdmin(SourceFile, None)
    with mock.patch.object(tasks.process_data_base, "delay") as delay, mock.patch.object(admin, "message_user") as message:
        admin.process_data_bases(request=None, queryset=SourceFile.objects.none())
    delay.assert_not_called()
    assert "Nenhum arquivo" in message.call_args.args[1]
