"""Descrição da fila de planilhas de preços ANP para a tela "Filas de processamento"."""

from __future__ import annotations

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

import workers
from anp.models import PricePublication

FAILED = (PricePublication.RECUSADO, PricePublication.FALHA)
SHOW = 10


def _item(publication: PricePublication, when) -> workers.QueueItem:
    return workers.QueueItem(
        label=publication.original_name,
        state=publication.get_status_display(),
        detail=publication.summary[:200],
        url=reverse("admin:anp_pricepublication_change", args=[publication.pk]),
        when=f"{timezone.localtime(when):%d/%m/%Y %H:%M}" if when else "",
    )


def describe() -> workers.QueueStatus:
    publications = PricePublication.objects.all()
    queued = publications.filter(status=PricePublication.NA_FILA)
    since = timezone.now() - timedelta(hours=24)
    return workers.QueueStatus(
        title="Preços ANP de asfaltos",
        queued=queued.count(),
        running=tuple(
            _item(p, p.started_at) for p in publications.filter(status=PricePublication.EM_ANDAMENTO)
        ),
        next_up=tuple(_item(p, p.queued_at) for p in queued.order_by("pk")[:SHOW]),
        recent=tuple(
            _item(p, p.finished_at)
            for p in publications.filter(finished_at__isnull=False).order_by("-finished_at")[:SHOW]
        ),
        failures_24h=publications.filter(status__in=FAILED, finished_at__gte=since).count(),
        url=reverse("admin:anp_pricepublication_changelist"),
    )
