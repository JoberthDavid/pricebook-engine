"""
Worker do backend configurado (WORKERS_BACKEND; padrão: polling).

    python manage.py run_worker            # fica rodando
    python manage.py run_worker --once     # processa o que houver e sai

Ctrl+C (ou SIGTERM, que o Railway manda num deploy) pede a parada: o
item em processamento termina antes de o worker sair. Um segundo Ctrl+C
sai imediatamente.
"""

from __future__ import annotations

import logging
import signal

from django.core.management.base import BaseCommand

import workers
from workers.backends import get_backend
from workers.backends.polling import POLL_INTERVAL
from workers.heartbeat import HeartbeatThread


class Command(BaseCommand):
    help = "Executa as filas registradas em segundo plano (backend em WORKERS_BACKEND)."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="processa o que houver e sai")
        parser.add_argument(
            "--no-heartbeat",
            action="store_true",
            help="não grava o sinal de vida (a tela Filas de processamento não mostra este worker)",
        )
        parser.add_argument(
            "--interval",
            type=float,
            default=POLL_INTERVAL,
            help=f"segundos entre consultas quando não há trabalho (padrão: {POLL_INTERVAL})",
        )

    def handle(self, *args, once: bool, interval: float, no_heartbeat: bool = False, **options):
        if not logging.getLogger().handlers:
            logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        for name in ("workers", *workers.registered()):
            logging.getLogger(name).setLevel(logging.INFO)

        stop = {"requested": False}

        def request_stop(signum, frame):
            if stop["requested"]:
                raise KeyboardInterrupt  # segundo pedido: sai já
            stop["requested"] = True
            self.stdout.write("parada pedida; termino o item atual e saio (Ctrl+C de novo para sair já)")

        signal.signal(signal.SIGINT, request_stop)
        signal.signal(signal.SIGTERM, request_stop)

        backend = get_backend()
        names = ", ".join(workers.registered()) or "nenhuma"
        self.stdout.write(f"worker iniciado ({type(backend).__name__}; filas: {names}; consulta a cada {interval:g} s)")
        heartbeat = None if no_heartbeat else HeartbeatThread(type(backend).__name__)
        if heartbeat is not None:
            heartbeat.start()  # sinal de vida para a tela "Filas de processamento"
        try:
            done = backend.run(once=once, interval=interval, should_stop=lambda: stop["requested"])
        finally:
            if heartbeat is not None:
                heartbeat.stop()
        self.stdout.write(f"worker encerrado; {done} item(ns) processado(s)")
