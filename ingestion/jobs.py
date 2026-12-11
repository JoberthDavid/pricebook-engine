"""
Fila de processamento no banco de dados (substitui o Celery e o Redis).

A fila é a própria tabela de histórico, `IngestionRun`:

    admin ──enqueue──▶ IngestionRun "na fila" (NF)
                              │
    worker ──claim_next──────▶ "em andamento" (AN)   [um por data-base]
                              │
           ──run_job─────────▶ gravado / parcial / recusado / falha

- `enqueue_file` e `enqueue_data_base` só criam linhas "na fila". Como é
  uma escrita no banco, ela entra na mesma transação de quem pediu: no
  envio de uma data-base, ou os arquivos e os pedidos são gravados
  juntos, ou nenhum deles.
- `claim_next` escolhe o próximo item e o marca "em andamento" numa
  transação. A linha é travada com SELECT ... FOR UPDATE SKIP LOCKED
  (no PostgreSQL), então dois workers nunca pegam o mesmo item. Uma
  data-base com um item em andamento não tem outro item escolhido até
  ele terminar: é o que garante os sintéticos gravados antes do
  analítico, e substitui a trava que ficava no Redis.
- `run_job` lê o arquivo do storage (S3 em produção) e chama o pipeline,
  que grava o resultado no próprio item.
- `drain` processa enquanto houver item pronto. Ela é registrada no app
  `workers` (IngestionConfig.ready), que decide quando chamá-la: hoje o
  comando `python manage.py run_worker` consulta a cada poucos segundos;
  com outro backend (Celery, por exemplo), uma mensagem a dispara.
  `enqueue_file` avisa o `workers` (notify) depois do commit.

Se o worker morrer no meio (deploy, falta de memória), o item fica "em
andamento". Depois de STALE_AFTER sem terminar, ele é marcado como falha
e deixa de bloquear a data-base.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

import workers
from core import files
from sicro.models import SourceFile
from ingestion import history, ordering, pipeline
from ingestion.models import IngestionRun
from structures.choices import ANALITICO
from structures.result import ParseIssue

logger = logging.getLogger(__name__)

# Bem acima do processamento mais lento conhecido (analítico em PDF, ~6 min).
STALE_AFTER = timedelta(hours=2)


# ----------------------------------------------------------------------
# Pedir processamento
# ----------------------------------------------------------------------


def enqueue_file(source_file: SourceFile, *, derive_missing_quantity: bool = False) -> IngestionRun | None:
    """
    Coloca o arquivo na fila. Devolve None se ele já está na fila ou em
    andamento (pedir duas vezes não processa duas vezes).
    `derive_missing_quantity`: ver ingestion.quantities.
    """
    if IngestionRun.objects.filter(source_file=source_file, outcome__in=IngestionRun.ACTIVE).exists():
        return None
    run = IngestionRun.objects.create(
        source_file=source_file,
        outcome=IngestionRun.NA_FILA,
        derive_missing_quantity=derive_missing_quantity,
    )
    # Depois do commit: o worker não pode procurar uma linha que ainda não existe para ele.
    transaction.on_commit(workers.notify)
    return run


def enqueue_data_base(methodology: str, data_base: date) -> list[IngestionRun]:
    """Coloca na fila os arquivos pendentes da data-base, na ordem de processamento."""
    runs = [enqueue_file(source_file) for source_file in ordering.pending_files(methodology, data_base)]
    return [run for run in runs if run is not None]


# ----------------------------------------------------------------------
# Escolher o próximo
# ----------------------------------------------------------------------


def release_stale(now=None) -> int:
    """Marca como falha os itens "em andamento" há mais de STALE_AFTER (o worker morreu)."""
    now = now or timezone.now()
    stale = IngestionRun.objects.filter(outcome=IngestionRun.EM_ANDAMENTO, started_at__lt=now - STALE_AFTER)
    count = 0
    for run in stale.select_related("source_file"):
        message = f"processamento interrompido: em andamento desde {run.started_at:%d/%m/%Y %H:%M} sem terminar"
        history.finish(run, IngestionRun.FALHA, summary=message, issues=(ParseIssue.error(message),), refused=True)
        logger.warning("%s: %s", run.source_file, message)
        count += 1
    return count


def _data_base(run: IngestionRun) -> tuple[str, date]:
    return run.source_file.methodology, run.source_file.data_base


def claim_next(now=None) -> IngestionRun | None:
    """
    Escolhe o próximo item e o marca "em andamento".

    Regras:
    - a data-base que entrou primeiro na fila é atendida primeiro;
    - dentro dela, a ordem de `ingestion.ordering` (sintéticos antes do
      analítico), mesmo que o analítico tenha sido pedido antes;
    - uma data-base com item em andamento espera ele terminar.
    """
    release_stale(now)
    with transaction.atomic():
        busy = {
            (methodology, data_base)
            for methodology, data_base in IngestionRun.objects.filter(outcome=IngestionRun.EM_ANDAMENTO).values_list(
                "source_file__methodology", "source_file__data_base"
            )
        }
        queued = list(
            IngestionRun.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("source_file")
            .filter(outcome=IngestionRun.NA_FILA)
            .order_by("pk")
        )
        free = [run for run in queued if _data_base(run) not in busy]
        if not free:
            return None
        first = _data_base(free[0])
        run = min(
            (candidate for candidate in free if _data_base(candidate) == first),
            key=lambda candidate: ordering.processing_key(candidate.source_file),
        )
        run.outcome = IngestionRun.EM_ANDAMENTO
        run.started_at = now or timezone.now()
        run.save(update_fields=["outcome", "started_at"])
        return run


# ----------------------------------------------------------------------
# Processar
# ----------------------------------------------------------------------


def read_content(source_file: SourceFile) -> bytes:
    """Bytes do arquivo, pelo storage configurado (S3 em produção)."""
    return files.read(source_file.upload)


def run_job(run: IngestionRun) -> bool:
    """Processa um item "em andamento". True se gravou (o arquivo fica como processado)."""
    source_file = run.source_file

    # O analítico consulta os itens e as composições dos sintéticos da
    # mesma data-base. Sem eles, a gravação seria recusada.
    if source_file.type_file == ANALITICO:
        missing = ordering.missing_synthetics(source_file)
        if missing:
            message = "analítico recusado; faltam os sintéticos processados da data-base: " + ", ".join(missing)
            logger.error("%s: %s", source_file, message)
            pipeline.refuse_without_parsing(source_file, message, run=run)
            return False

    try:
        content = read_content(source_file)
    except Exception as error:
        message = f"não foi possível ler o arquivo no storage: {type(error).__name__}: {error}"
        logger.exception("%s: %s", source_file, message)
        history.start(source_file, run)
        history.finish(run, IngestionRun.FALHA, summary=message, issues=(ParseIssue.error(message),), refused=True)
        return False

    try:
        pipeline.process(content, source_file, run=run)
    except pipeline.IngestionRefused:
        return False  # já registrado no histórico
    except Exception:
        logger.exception("%s: falha inesperada", source_file)  # também já registrada
        return False

    source_file.status = True
    source_file.save(update_fields=["status"])
    return True


# ----------------------------------------------------------------------
# Drenagem (chamada pelo app workers)
# ----------------------------------------------------------------------


def drain(should_stop: Callable[[], bool] = lambda: False) -> int:
    """
    Processa os itens prontos, um por vez, até a fila não ter mais nenhum
    disponível ou `should_stop()` pedir a parada (verificado entre um item
    e outro). Devolve quantos processou. Segura para rodar em mais de um
    processo: cada item é reservado por `claim_next`.
    """
    done = 0
    while not should_stop():
        run = claim_next()
        if run is None:
            break
        logger.info("processando %s (item %s da fila)", run.source_file, run.pk)
        ok = run_job(run)
        run.refresh_from_db()
        logger.info("%s: %s - %s", run.source_file, run.get_outcome_display(), run.summary)
        if not ok:
            logger.warning("%s: não gravado; veja os problemas no admin", run.source_file)
        done += 1
    return done
