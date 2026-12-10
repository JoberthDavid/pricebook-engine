"""
Sinal de vida do worker (WorkerHeartbeat).

O comando run_worker inicia uma thread que grava o sinal a cada
INTERVAL segundos, inclusive durante um item longo (uma validação pode
levar horas). Um worker sem sinal há mais de ALIVE_FOR é considerado
parado. Na saída normal, o registro é apagado.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
from datetime import timedelta

from django.db import close_old_connections, connection
from django.utils import timezone

from workers.models import WorkerHeartbeat

logger = logging.getLogger(__name__)

INTERVAL = 15  # segundos entre sinais
ALIVE_FOR = timedelta(seconds=60)  # sem sinal há mais que isso: parado
FORGET_AFTER = timedelta(days=1)  # registros de workers parados há mais que isso somem da tela


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def beat(identifier: str, backend: str, started_at) -> None:
    now = timezone.now()
    WorkerHeartbeat.objects.update_or_create(
        worker_id=identifier,
        defaults={
            "hostname": identifier.rsplit(":", 1)[0],
            "pid": int(identifier.rsplit(":", 1)[1]),
            "backend": backend,
            "started_at": started_at,
            "last_seen": now,
        },
    )


def forget(identifier: str) -> None:
    WorkerHeartbeat.objects.filter(worker_id=identifier).delete()


def alive(now=None):
    now = now or timezone.now()
    return WorkerHeartbeat.objects.filter(last_seen__gte=now - ALIVE_FOR)


def recent(now=None):
    """Workers vivos e os parados há pouco (para a tela mostrar que pararam)."""
    now = now or timezone.now()
    WorkerHeartbeat.objects.filter(last_seen__lt=now - FORGET_AFTER).delete()
    return WorkerHeartbeat.objects.all()


class HeartbeatThread(threading.Thread):
    def __init__(self, backend: str, interval: float = INTERVAL):
        super().__init__(name="worker-heartbeat", daemon=True)
        self.identifier = worker_id()
        self.backend = backend
        self.interval = interval
        self.started_at = timezone.now()
        self._stop_event = threading.Event()

    def run(self) -> None:
        try:
            while not self._stop_event.is_set():
                try:
                    close_old_connections()
                    beat(self.identifier, self.backend, self.started_at)
                except Exception:
                    logger.exception("não foi possível gravar o sinal de vida do worker")
                self._stop_event.wait(self.interval)
        finally:
            connection.close()

    def stop(self) -> None:
        self._stop_event.set()
        self.join(timeout=self.interval + 5)
        try:
            forget(self.identifier)
        except Exception:
            logger.exception("não foi possível apagar o sinal de vida do worker")
