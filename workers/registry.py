"""Registro das funções de drenagem e o aviso de trabalho novo."""

from __future__ import annotations

import logging
from collections.abc import Callable

logger = logging.getLogger(__name__)

# Uma drenagem recebe "devo parar?" e devolve quantos itens processou.
# Ela para quando não houver mais nada pronto ou quando should_stop()
# ficar verdadeiro (entre um item e outro, nunca no meio).
Drain = Callable[[Callable[[], bool]], int]

_drains: dict[str, Drain] = {}
# Função sem argumentos que descreve a fila (workers.status.QueueStatus),
# para a tela "Filas de processamento" do admin. Opcional.
_statuses: dict[str, Callable] = {}


def register(name: str, drain: Drain, status: Callable | None = None) -> None:
    """Registra a drenagem de um app (chamado no AppConfig.ready do app)."""
    if name in _drains and _drains[name] is not drain:
        raise ValueError(f"já existe uma drenagem registrada como {name!r}")
    _drains[name] = drain
    if status is not None:
        _statuses[name] = status


def unregister(name: str) -> None:
    _drains.pop(name, None)
    _statuses.pop(name, None)


def statuses() -> dict[str, Callable]:
    return dict(_statuses)


def registered() -> dict[str, Drain]:
    return dict(_drains)


def drain_all(should_stop: Callable[[], bool] = lambda: False) -> int:
    """Roda todas as drenagens registradas, uma vez cada. Devolve o total processado."""
    total = 0
    for name, drain in _drains.items():
        if should_stop():
            break
        try:
            total += drain(should_stop)
        except Exception:
            # Uma drenagem com defeito não derruba o worker nem as outras.
            logger.exception("drenagem %r falhou", name)
    return total


def notify() -> None:
    """Avisa o backend configurado de que há trabalho novo."""
    from workers.backends import get_backend

    get_backend().notify()
