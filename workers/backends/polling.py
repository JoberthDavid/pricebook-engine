"""
Backend de polling: o worker consulta as filas (pelas drenagens
registradas) a cada `interval` segundos. Não precisa de broker; a fila
fica no banco do app de negócio.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from workers.registry import drain_all

POLL_INTERVAL = 5  # segundos entre consultas quando não há trabalho


class PollingBackend:
    def notify(self) -> None:
        """Nada a fazer: o worker encontra o trabalho na próxima consulta."""

    def run(
        self,
        *,
        once: bool = False,
        interval: float = POLL_INTERVAL,
        should_stop: Callable[[], bool] = lambda: False,
        sleep: Callable[[float], None] = time.sleep,
    ) -> int:
        """Drena até `should_stop()` (ou até não haver trabalho, com `once`). Devolve o total."""
        done = 0
        while not should_stop():
            processed = drain_all(should_stop)
            done += processed
            if processed:
                continue
            if once:
                break
            sleep(interval)
        return done
