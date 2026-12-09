"""
Worker da fila de processamento (ingestion.jobs).

    python manage.py ingestion_worker            # fica rodando
    python manage.py ingestion_worker --once     # processa o que há na fila e sai

Ctrl+C (ou SIGTERM, que o Railway manda num deploy) pede a parada: o
arquivo em processamento termina antes de o worker sair.
"""

from __future__ import annotations

import logging
import signal

from django.core.management.base import BaseCommand

from ingestion import jobs


class Command(BaseCommand):
    help = "Processa a fila de arquivos (IngestionRun 'na fila'), um de cada vez."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="processa a fila atual e sai")
        parser.add_argument(
            "--interval",
            type=float,
            default=jobs.POLL_INTERVAL,
            help=f"segundos entre consultas com a fila vazia (padrão: {jobs.POLL_INTERVAL})",
        )

    def handle(self, *args, once: bool, interval: float, **options):
        if not logging.getLogger().handlers:
            logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        logging.getLogger("ingestion").setLevel(logging.INFO)

        stop = {"requested": False}

        def request_stop(signum, frame):
            if stop["requested"]:
                raise KeyboardInterrupt  # segundo Ctrl+C: sai já
            stop["requested"] = True
            self.stdout.write("parada pedida; termino o arquivo atual e saio (Ctrl+C de novo para sair já)")

        signal.signal(signal.SIGINT, request_stop)
        signal.signal(signal.SIGTERM, request_stop)

        self.stdout.write(f"worker da fila iniciado (consulta a cada {interval:g} s)")
        done = jobs.work(once=once, interval=interval, should_stop=lambda: stop["requested"])
        self.stdout.write(f"worker encerrado; {done} arquivo(s) processado(s)")
