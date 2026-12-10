"""
Situação de uma fila, para a tela "Filas de processamento" do admin.

Cada app que registra uma drenagem pode registrar também uma função que
descreve a sua fila (`workers.register(nome, drain, status=funcao)`). O
workers só mostra o que recebe: não conhece as tabelas dos apps.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class QueueItem:
    label: str  # o que é (ex.: o arquivo)
    state: str  # situação, já em texto (ex.: "Na fila", "Gravado")
    detail: str = ""  # andamento, resumo ou motivo
    url: str = ""  # página do item no admin
    when: str = ""  # quando entrou na fila ou terminou, já formatado


@dataclass(frozen=True)
class QueueStatus:
    title: str
    queued: int
    running: tuple[QueueItem, ...] = ()
    next_up: tuple[QueueItem, ...] = ()  # os próximos da fila
    recent: tuple[QueueItem, ...] = ()  # os últimos que terminaram
    failures_24h: int = 0
    url: str = ""  # lista completa no admin
    notes: tuple[str, ...] = field(default_factory=tuple)
