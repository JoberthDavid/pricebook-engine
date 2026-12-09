"""
Backends de execução. O backend é escolhido em `settings.WORKERS_BACKEND`
(caminho de importação da classe); o padrão é o de polling.

Um backend implementa:

- `notify()`: chamado depois que um app põe trabalho na fila. No polling
  não faz nada (o worker descobre sozinho na próxima consulta); num
  backend com broker (Celery, RabbitMQ) manda uma mensagem que acorda um
  worker, e a tarefa desse worker chama `workers.drain_all()`.
- `run(once, interval, should_stop)`: o laço do worker, usado pelo
  comando `run_worker`. Backends cujo worker é outro programa (ex.:
  `celery worker`) podem recusar, com uma mensagem dizendo o que rodar.

Para trocar por Celery, por exemplo: criar `workers/backends/celery.py`
com uma tarefa que chama `drain_all()` e um `notify()` que a enfileira
com `.delay()`, apontar `WORKERS_BACKEND` para ele e trocar o processo
`worker` do Procfile por `celery -A config worker`. O app de negócio não
muda.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Protocol

DEFAULT_BACKEND = "workers.backends.polling.PollingBackend"


class Backend(Protocol):
    def notify(self) -> None: ...

    def run(self, *, once: bool, interval: float, should_stop) -> int: ...


@lru_cache(maxsize=None)
def _load(path: str) -> Backend:
    from django.utils.module_loading import import_string

    return import_string(path)()


def get_backend() -> Backend:
    from django.conf import settings

    return _load(getattr(settings, "WORKERS_BACKEND", DEFAULT_BACKEND))
