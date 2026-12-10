"""
Tela "Filas de processamento": se há worker rodando e, para cada fila
registrada no workers, o que está em andamento, os próximos da fila e os
últimos que terminaram. As filas são descritas pelos próprios apps
(função `status` no workers.register).
"""

from __future__ import annotations

import logging

from django.contrib import admin
from django.template.response import TemplateResponse
from django.utils import timezone

from workers import heartbeat
from workers.models import WorkerHeartbeat
from workers.registry import statuses
from workers.status import QueueStatus

logger = logging.getLogger(__name__)


def _queues() -> list[tuple[str, QueueStatus | None, str]]:
    queues = []
    for name, describe in statuses().items():
        try:
            queues.append((name, describe(), ""))
        except Exception as error:  # uma fila com defeito não derruba a tela
            logger.exception("não foi possível descrever a fila %r", name)
            queues.append((name, None, f"{type(error).__name__}: {error}"))
    return queues


@admin.register(WorkerHeartbeat)
class WorkerDashboardAdmin(admin.ModelAdmin):
    """A lista deste model é a tela das filas (o model guarda só o sinal de vida)."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        now = timezone.now()
        workers = []
        for worker in heartbeat.recent(now):
            workers.append(
                {
                    "worker": worker,
                    "alive": worker.last_seen >= now - heartbeat.ALIVE_FOR,
                    "seconds": int((now - worker.last_seen).total_seconds()),
                }
            )
        context = {
            **self.admin_site.each_context(request),
            "title": "Filas de processamento",
            "opts": self.model._meta,
            "workers": workers,
            "any_alive": any(item["alive"] for item in workers),
            "queues": _queues(),
            "refresh": 10,
            **(extra_context or {}),
        }
        return TemplateResponse(request, "admin/workers/dashboard.html", context)
