"""Descrição da fila de validação para a tela "Filas de processamento"."""

from __future__ import annotations

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

import workers
from validations.models import ValidationRequest

SHOW = 10


def _detail(request: ValidationRequest) -> str:
    scope = f"{len(request.codes)} composição(ões)" if request.codes else "todas as composições do mês"
    if request.status == ValidationRequest.EM_ANDAMENTO and request.total:
        return f"{scope}: {request.processed}/{request.total} ({100 * request.processed // request.total}%)"
    if request.finished_at:
        return request.summary[:200]
    return scope


def _item(request: ValidationRequest, when) -> workers.QueueItem:
    return workers.QueueItem(
        label=str(request.source_file),
        state=request.get_status_display(),
        detail=_detail(request),
        url=reverse("admin:validations_validationrequest_change", args=[request.pk]),
        when=f"{timezone.localtime(when):%d/%m/%Y %H:%M}" if when else "",
    )


def describe() -> workers.QueueStatus:
    requests = ValidationRequest.objects.select_related("source_file")
    queued = requests.filter(status=ValidationRequest.NA_FILA)
    since = timezone.now() - timedelta(hours=24)
    return workers.QueueStatus(
        title="Validação das composições (composition-engine)",
        queued=queued.count(),
        running=tuple(_item(r, r.started_at) for r in requests.filter(status=ValidationRequest.EM_ANDAMENTO)),
        next_up=tuple(_item(r, r.queued_at) for r in queued.order_by("pk")[:SHOW]),
        recent=tuple(
            _item(r, r.finished_at) for r in requests.filter(finished_at__isnull=False).order_by("-finished_at")[:SHOW]
        ),
        failures_24h=requests.filter(status=ValidationRequest.FALHA, finished_at__gte=since).count(),
        url=reverse("admin:validations_validationrequest_changelist"),
        notes=("Cada composição é calculada no composition-engine, pelo manifold-api; um mês inteiro pode levar horas.",),
    )
