"""Descrição da fila de processamento de arquivos para a tela "Filas de processamento"."""

from __future__ import annotations

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

import workers
from ingestion.models import IngestionRun

FAILED = (IngestionRun.RECUSADO, IngestionRun.FALHA)
SHOW = 10


def _item(run: IngestionRun, when) -> workers.QueueItem:
    return workers.QueueItem(
        label=str(run.source_file),
        state=run.get_outcome_display(),
        detail=run.summary[:200],
        url=reverse("admin:ingestion_ingestionrun_change", args=[run.pk]),
        when=f"{timezone.localtime(when):%d/%m/%Y %H:%M}" if when else "",
    )


def describe() -> workers.QueueStatus:
    runs = IngestionRun.objects.select_related("source_file")
    queued = runs.filter(outcome=IngestionRun.NA_FILA)
    since = timezone.now() - timedelta(hours=24)
    return workers.QueueStatus(
        title="Processamento de arquivos",
        queued=queued.count(),
        running=tuple(_item(r, r.started_at) for r in runs.filter(outcome=IngestionRun.EM_ANDAMENTO)),
        next_up=tuple(_item(r, r.queued_at) for r in queued.order_by("pk")[:SHOW]),
        recent=tuple(
            _item(r, r.finished_at)
            for r in runs.filter(finished_at__isnull=False).order_by("-finished_at")[:SHOW]
        ),
        failures_24h=runs.filter(outcome__in=FAILED, finished_at__gte=since).count(),
        url=reverse("admin:ingestion_ingestionrun_changelist"),
        notes=("Uma data-base é processada um arquivo por vez: sintéticos antes do analítico.",),
    )
