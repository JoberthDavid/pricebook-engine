"""
Fila de validação das composições (ValidationRequest), executada pelo
worker do app workers.

    admin ── enqueue(SI) ──▶ ValidationRequest "na fila"
    worker ── drain ──▶ claim_next ──▶ "em andamento"
                       run_request: para cada composição do analítico do mês
                         custo = composition-engine (pelo manifold-api)
                         referência = preço da composição no SI
                         |custo - referência| <= tolerância → validada
                                                senão        → divergente
                         falha no cálculo                    → erro
                       ──▶ "concluído" (ou "falha", se o caminho até o
                           composition-engine cair)

- As composições são as do analítico do mês (a estrutura vale para todas
  as UFs); os preços de referência, os do SI do pedido (UF e sistema).
- Os resultados são gravados em lotes, com o andamento no pedido, para o
  admin mostrar o progresso.
- Parada pedida (Ctrl+C, deploy): o pedido volta para a fila e, na
  próxima vez, continua das composições que faltam.
- Muitas falhas seguidas indicam que o problema não é das composições: o
  pedido para como falha, em vez de passar horas registrando erros.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

import workers
from sicro.models import Composition, MonetaryValue, SourceFile
from sicro.usefuls.choices import ANALITICO, SINTETICO
from validations.manifold import CalculationContext, CalculationError, ManifoldClient, ManifoldUnavailable
from validations import timing
from validations.models import CompositionValidation, ValidationRequest

logger = logging.getLogger(__name__)

BATCH_SIZE = 50  # resultados gravados (e andamento atualizado) a cada N composições
MAX_CONSECUTIVE_FAILURES = 20
STALE_AFTER = timedelta(hours=12)  # uma validação completa pode levar horas


class NotASynthetic(ValueError):
    pass


def tolerance() -> Decimal:
    return Decimal(str(getattr(settings, "VALIDATION_TOLERANCE", "0.02")))


# ----------------------------------------------------------------------
# Pedir
# ----------------------------------------------------------------------


def enqueue(source_file: SourceFile, codes: list[str] | None = None) -> ValidationRequest | None:
    """
    Pede a validação das composições de um SI: todas as do analítico do
    mês ou só `codes`. None se já houver um pedido ativo para o SI que
    cubra essas composições (pedir duas vezes não valida duas vezes).
    """
    if source_file.type_file != SINTETICO:
        raise NotASynthetic("a validação é pedida num sintético de composições (SI)")
    codes = sorted(set(codes or []))
    for active in ValidationRequest.objects.filter(source_file=source_file, status__in=ValidationRequest.ACTIVE):
        if not active.codes or set(codes) <= set(active.codes) and codes:
            return None
    request = ValidationRequest.objects.create(source_file=source_file, tolerance=tolerance(), codes=codes)
    transaction.on_commit(workers.notify)
    return request


def synthetics_of(methodology: str, data_base, uf: str | None = None, type_system: str | None = None):
    """Os SI de uma data-base (todas as UFs e sistemas, ou os escolhidos)."""
    found = SourceFile.objects.filter(methodology=methodology, data_base=data_base, type_file=SINTETICO)
    if uf:
        found = found.filter(uf=uf)
    if type_system:
        found = found.filter(type_system=type_system)
    return found.order_by("uf", "type_system")


def enqueue_data_base(methodology: str, data_base, uf: str | None = None, type_system: str | None = None):
    """Pede a validação de todas as composições do mês para cada SI escolhido. Devolve (pedidos, já ativos)."""
    synthetics = list(synthetics_of(methodology, data_base, uf, type_system))
    created = [request for request in (enqueue(si) for si in synthetics) if request is not None]
    return created, len(synthetics) - len(created)


def enqueue_compositions(compositions) -> tuple[list[ValidationRequest], int]:
    """
    Pede a validação das composições escolhidas, em cada mês em que elas
    estão no analítico e para cada SI (UF e sistema) desse mês. Devolve
    (pedidos, SIs que já tinham pedido ativo).
    """
    by_month: dict[tuple[str, object], set[str]] = {}
    for composition in compositions.select_related("generic_item").prefetch_related("source_files"):
        if composition.generic_item is None:
            continue
        for analytic in composition.source_files.all():
            if analytic.type_file == ANALITICO:
                by_month.setdefault((analytic.methodology, analytic.data_base), set()).add(
                    composition.generic_item.code
                )
    created, skipped = [], 0
    for (methodology, data_base), codes in sorted(by_month.items(), key=lambda item: (item[0][0], item[0][1])):
        for si in synthetics_of(methodology, data_base):
            request = enqueue(si, sorted(codes))
            if request is None:
                skipped += 1
            else:
                created.append(request)
    return created, skipped


# ----------------------------------------------------------------------
# Escolher o próximo
# ----------------------------------------------------------------------


def release_stale(now=None) -> int:
    now = now or timezone.now()
    stale = ValidationRequest.objects.filter(status=ValidationRequest.EM_ANDAMENTO, started_at__lt=now - STALE_AFTER)
    return stale.update(
        status=ValidationRequest.FALHA,
        finished_at=now,
        summary="validação interrompida: em andamento por tempo demais sem terminar",
    )


def claim_next(now=None) -> ValidationRequest | None:
    release_stale(now)
    with transaction.atomic():
        request = (
            ValidationRequest.objects.select_for_update(skip_locked=True)
            .filter(status=ValidationRequest.NA_FILA)
            .order_by("pk")
            .first()
        )
        if request is None:
            return None
        request.status = ValidationRequest.EM_ANDAMENTO
        request.started_at = request.started_at or now or timezone.now()
        request.save(update_fields=["status", "started_at"])
        return request


# ----------------------------------------------------------------------
# Processar
# ----------------------------------------------------------------------


def compositions_of_month(source_file: SourceFile):
    """Composições do analítico do mesmo mês do SI, por código."""
    return (
        Composition.objects.filter(
            source_files__methodology=source_file.methodology,
            source_files__data_base=source_file.data_base,
            source_files__type_file=ANALITICO,
            generic_item__isnull=False,
        )
        .select_related("generic_item")
        .distinct()
        .order_by("generic_item__code")
    )


def reference_costs(source_file: SourceFile) -> dict[int, Decimal]:
    """Preço de cada composição no SI (generic_item_id → valor)."""
    return dict(
        MonetaryValue.objects.filter(source_file=source_file).values_list("generic_item_id", "monetary_value")
    )


def _status(computed: Decimal, reference: Decimal | None, limit: Decimal) -> tuple[str, str]:
    if reference is None:
        return CompositionValidation.ERRO, "composição sem preço de referência no SI"
    if abs(computed - reference) <= limit:
        return CompositionValidation.VALIDADA, ""
    return CompositionValidation.DIVERGENTE, f"diferença acima da tolerância de {limit}"


def _save(rows: list[CompositionValidation], request: ValidationRequest) -> None:
    with transaction.atomic():
        CompositionValidation.objects.bulk_create(
            rows,
            update_conflicts=True,
            unique_fields=["composition", "source_file"],
            update_fields=[
                "status", "computed_cost", "reference_cost", "difference", "message", "validated_at", "duration",
                "request",
            ],  # fmt: skip
        )
        request.save(update_fields=["processed", "validated", "divergent", "failed", "total", "elapsed_seconds"])


def _timing(request: ValidationRequest) -> str:
    """'em 3 min 12 s, 2,1 s por composição'."""
    total = timing.wall_time(request)
    avg = timing.average(request)
    text = f"em {timing.duration(total)}" if total is not None else ""
    if avg is not None:
        text += f", {timing.number(avg)} s por composição"
    return text


def run_request(
    request: ValidationRequest,
    client: ManifoldClient | None = None,
    should_stop: Callable[[], bool] = lambda: False,
) -> None:
    """Valida as composições que faltam no pedido. Grava o resultado no próprio pedido."""
    source_file = request.source_file
    try:
        client = client or ManifoldClient.from_settings()
    except ManifoldUnavailable as error:
        _finish(request, ValidationRequest.FALHA, str(error))
        return

    context = CalculationContext(
        uf=source_file.uf,
        type_system=source_file.type_system,
        methodology=source_file.methodology,
        monetary_base_date=source_file.data_base,
        reference_base_date=source_file.data_base,
    )
    compositions = compositions_of_month(source_file)
    if request.codes:
        compositions = compositions.filter(generic_item__code__in=request.codes)
    compositions = list(compositions)
    if not compositions:
        message = (
            "nenhuma das composições pedidas está no analítico deste mês"
            if request.codes
            else "nenhuma composição do analítico deste mês; ingira o analítico antes"
        )
        _finish(request, ValidationRequest.FALHA, message)
        return

    done = set(request.results.values_list("composition_id", flat=True))
    references = reference_costs(source_file)
    request.total = len(compositions)
    rows: list[CompositionValidation] = []
    consecutive_failures = 0

    for composition in compositions:
        if composition.pk in done:
            continue
        if should_stop():
            _save(rows, request)
            request.status = ValidationRequest.NA_FILA
            request.save(update_fields=["status"])
            logger.info("%s: validação pausada em %d/%d; volta para a fila", source_file, request.processed, request.total)
            return

        code = composition.generic_item.code
        reference = references.get(composition.generic_item_id)
        started = time.monotonic()
        try:
            computed = client.calculate(code, context)
        except ManifoldUnavailable as error:
            request.elapsed_seconds += time.monotonic() - started
            _save(rows, request)
            _finish(request, ValidationRequest.FALHA, f"{error} (parou em {request.processed}/{request.total})")
            return
        except CalculationError as error:
            elapsed = time.monotonic() - started
            consecutive_failures += 1
            status, message, computed = CompositionValidation.ERRO, str(error), None
        else:
            elapsed = time.monotonic() - started
            consecutive_failures = 0
            status, message = _status(computed, reference, request.tolerance)
        request.elapsed_seconds += elapsed

        rows.append(
            CompositionValidation(
                composition=composition,
                source_file=source_file,
                status=status,
                computed_cost=computed,
                reference_cost=reference,
                difference=computed - reference if computed is not None and reference is not None else None,
                message=message,
                validated_at=timezone.now(),
                duration=round(elapsed, 3),
                request=request,
            )
        )
        request.processed += 1
        request.validated += status == CompositionValidation.VALIDADA
        request.divergent += status == CompositionValidation.DIVERGENTE
        request.failed += status == CompositionValidation.ERRO

        if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
            _save(rows, request)
            _finish(
                request,
                ValidationRequest.FALHA,
                f"{consecutive_failures} cálculos seguidos falharam (último: {message}); "
                f"confira o composition-engine (parou em {request.processed}/{request.total})",
            )
            return
        if len(rows) >= BATCH_SIZE:
            _save(rows, request)
            rows = []

    _save(rows, request)
    _finish(
        request,
        ValidationRequest.CONCLUIDO,
        f"{request.validated} validadas, {request.divergent} divergentes, {request.failed} com erro "
        f"(tolerância {request.tolerance}); {_timing(request)}",
    )


def _finish(request: ValidationRequest, status: str, summary: str) -> None:
    request.status = status
    request.summary = summary
    request.finished_at = timezone.now()
    request.save(update_fields=["status", "summary", "finished_at"])
    log = logger.info if status == ValidationRequest.CONCLUIDO else logger.warning
    log("%s: validação %s - %s", request.source_file, request.get_status_display().lower(), summary)


# ----------------------------------------------------------------------
# Drenagem (chamada pelo app workers)
# ----------------------------------------------------------------------


def drain(should_stop: Callable[[], bool] = lambda: False) -> int:
    done = 0
    while not should_stop():
        request = claim_next()
        if request is None:
            break
        logger.info("validando composições de %s (pedido %s)", request.source_file, request.pk)
        run_request(request, should_stop=should_stop)
        done += 1
    return done
