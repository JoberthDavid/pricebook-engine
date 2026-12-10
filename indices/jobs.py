"""
Fila de processamento dos PDFs de índices, no banco de dados.

Como em ingestion.jobs, a fila é a própria tabela: `IndexPublication`.

    admin ──store/enqueue──▶ publicação "na fila" (NF)
    worker ──claim_next────▶ "em andamento" (AN)
           ──run_publication▶ gravado (OK) / recusado (RE) / falha (FA)

Regras da gravação:

- Cada rótulo do PDF (nome normalizado + base) precisa ter uma grafia
  cadastrada em alguma série. Se algum não tiver, o PDF inteiro é
  recusado e o resumo lista os rótulos: cadastre a grafia na série (ou
  crie a série) e reprocesse.
- Qualquer erro do leitor (número na coluna errada, mês repetido)
  recusa o PDF: nada é gravado.
- Um mês ainda sem valor é gravado. Um mês com outro valor é atualizado
  e a mudança fica em AdjustmentIndexRevision. Um mês com o mesmo valor
  não muda.
- Variação acima de JUMP_WARNING de um mês para o seguinte vira aviso:
  costuma ser preço de verdade (asfaltos), mas vale olhar.
"""

from __future__ import annotations

import io
import logging
import zipfile
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

import workers
from core import files, uploads
from core.models import INDICES_DNIT
from indices.models import (
    AdjustmentIndex,
    AdjustmentIndexAlias,
    AdjustmentIndexRevision,
    AdjustmentIndexValue,
    IndexPublication,
    month_label,
)
from parsers_indices import reader

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(hours=1)
JUMP_WARNING = Decimal("0.15")


# ----------------------------------------------------------------------
# Envio
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class Upload:
    name: str
    publication: IndexPublication | None  # None quando recusado no envio
    message: str = ""


def expand(name: str, content: bytes) -> list[tuple[str, bytes]]:
    """Um PDF vira [(nome, conteúdo)]; um zip vira os PDFs que ele tem (em qualquer pasta)."""
    if not zipfile.is_zipfile(io.BytesIO(content)):
        return [(name, content)]
    files = []
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        for info in sorted(archive.infolist(), key=lambda i: i.filename):
            base = info.filename.rsplit("/", 1)[-1]
            if info.is_dir() or base.startswith(".") or info.filename.startswith("__MACOSX/"):
                continue
            files.append((base, archive.read(info)))
    return files


def store(name: str, content: bytes) -> Upload:
    """Grava um PDF como publicação e coloca na fila. Conteúdo repetido é recusado."""
    if not name.lower().endswith(".pdf") or not content.startswith(b"%PDF"):
        return Upload(name, None, "não é um PDF")
    stored = files.store(INDICES_DNIT, name, content)
    if not stored.ok:
        return Upload(name, None, stored.message)
    publication = IndexPublication.objects.create(upload=stored.file)
    transaction.on_commit(workers.notify)
    return Upload(name, publication)


def store_many(name: str, content: bytes) -> list[Upload]:
    return [store(file_name, file_content) for file_name, file_content in expand(name, content)]


def enqueue(publication: IndexPublication) -> bool:
    """Coloca de novo na fila (reprocessar). False se já está na fila ou em andamento."""
    if publication.status in IndexPublication.ACTIVE:
        return False
    publication.status = IndexPublication.NA_FILA
    publication.queued_at = timezone.now()
    publication.started_at = publication.finished_at = None
    publication.save(update_fields=["status", "queued_at", "started_at", "finished_at"])
    transaction.on_commit(workers.notify)
    return True


# ----------------------------------------------------------------------
# Tela única de envio (core.uploads)
# ----------------------------------------------------------------------


def receive(received) -> "uploads.Outcome":
    outcome = uploads.Outcome()
    for item in received:
        result = store(item.name, item.content)
        if result.publication is None:
            outcome.refused.append((item.name, result.message))
        else:
            outcome.queued.append(item.name)
    return outcome


def publication_of(record) -> IndexPublication | None:
    try:
        return record.indices_publication
    except IndexPublication.DoesNotExist:
        return None


def status(record) -> "uploads.Status | None":
    publication = publication_of(record)
    if publication is None:
        return None
    url = reverse("admin:indices_indexpublication_change", args=[publication.pk])
    return uploads.Status(publication.get_status_display(), publication.summary, url)


def reprocess(record) -> bool:
    publication = publication_of(record)
    return publication is not None and enqueue(publication)


def source() -> "uploads.Source":
    return uploads.Source(
        kind=INDICES_DNIT,
        label="Índices de reajustamento (DNIT)",
        receive=receive,
        status=status,
        reprocess=reprocess,
        help="PDFs de índices de reajustamento de obras rodoviárias do DNIT, de qualquer ano.",
    )


# ----------------------------------------------------------------------
# Escolher o próximo
# ----------------------------------------------------------------------


def release_stale(now=None) -> int:
    now = now or timezone.now()
    stale = IndexPublication.objects.filter(status=IndexPublication.EM_ANDAMENTO, started_at__lt=now - STALE_AFTER)
    return stale.update(
        status=IndexPublication.FALHA,
        finished_at=now,
        summary="processamento interrompido: em andamento por tempo demais sem terminar",
    )


def claim_next(now=None) -> IndexPublication | None:
    release_stale(now)
    with transaction.atomic():
        publication = (
            IndexPublication.objects.select_for_update(skip_locked=True)
            .filter(status=IndexPublication.NA_FILA)
            .order_by("pk")
            .first()
        )
        if publication is None:
            return None
        publication.status = IndexPublication.EM_ANDAMENTO
        publication.started_at = now or timezone.now()
        publication.save(update_fields=["status", "started_at"])
        return publication


# ----------------------------------------------------------------------
# Processar
# ----------------------------------------------------------------------


def _issue(severity: str, message: str, origin=None, subject=None) -> dict:
    return {"severity": severity, "message": message, "origin": str(origin) if origin else "", "subject": subject or ""}


def _issues(result: reader.IndexReadResult) -> list[dict]:
    return [_issue(i.severity, i.message, i.origin, i.subject) for i in result.issues]


def series_by_label() -> dict[tuple[str, date], AdjustmentIndex]:
    aliases = AdjustmentIndexAlias.objects.select_related("index")
    return {(alias.normalized_label, alias.index.base_date): alias.index for alias in aliases}


def run_publication(publication: IndexPublication) -> IndexPublication:
    try:
        result = reader.read(files.read(publication.upload))
    except Exception as exc:  # PDF corrompido, storage fora do ar
        logger.exception("falha ao ler %s", publication)
        return _finish(publication, IndexPublication.FALHA, f"falha ao ler o arquivo: {exc}", [])

    issues = _issues(result)
    publication.values_count = len(result.values)
    if result.months:
        publication.first_month, publication.last_month = result.months[0], result.months[-1]
    if not result.ok:
        return _finish(publication, IndexPublication.RECUSADO, f"{len(result.errors)} erro(s) na leitura", issues)

    known = series_by_label()
    unknown = sorted({(v.label, v.base) for v in result.values if (v.key, v.base) not in known})
    if unknown:
        listed = "; ".join(f"{label} ({month_label(base)} = 100)" for label, base in unknown)
        issues += [
            _issue("error", f"série não cadastrada: {label} ({month_label(base)} = 100)", subject=label)
            for label, base in unknown
        ]
        return _finish(publication, IndexPublication.RECUSADO, f"rótulos sem série cadastrada: {listed}", issues)

    with transaction.atomic():
        new, revised = _save(publication, result, known)
        issues += _jumps(result, known)
    publication.new_values, publication.revised_values = new, revised
    warnings = sum(1 for i in issues if i["severity"] == "warning")
    summary = (
        f"{len(result.values)} valores de {month_label(publication.first_month)} a "
        f"{month_label(publication.last_month)}: {new} novos, {revised} revisados, {warnings} aviso(s)"
    )
    return _finish(publication, IndexPublication.GRAVADO, summary, issues)


def _save(publication, result, known) -> tuple[int, int]:
    by_index = defaultdict(dict)
    for value in result.values:
        by_index[known[(value.key, value.base)]][value.month] = value.value
    new = revised = 0
    now = timezone.now()
    for index, months in by_index.items():
        stored = {row.month: row for row in AdjustmentIndexValue.objects.filter(index=index, month__in=months)}
        create, update, revisions = [], [], []
        for month, value in months.items():
            row = stored.get(month)
            if row is None:
                create.append(AdjustmentIndexValue(index=index, month=month, value=value, publication=publication))
            elif row.value != value:
                revisions.append(
                    AdjustmentIndexRevision(
                        index=index,
                        month=month,
                        old_value=row.value,
                        new_value=value,
                        publication=publication,
                        revised_at=now,
                    )
                )
                row.value, row.publication = value, publication
                update.append(row)
        AdjustmentIndexValue.objects.bulk_create(create)
        AdjustmentIndexValue.objects.bulk_update(update, ["value", "publication"])
        AdjustmentIndexRevision.objects.bulk_create(revisions)
        new += len(create)
        revised += len(revisions)
    return new, revised


def _previous_month(month: date) -> date:
    return date(month.year - 1, 12, 1) if month.month == 1 else date(month.year, month.month - 1, 1)


def _jumps(result, known) -> list[dict]:
    """Variações grandes de um mês para o seguinte, olhando também os meses já gravados."""
    indexes = {known[(v.key, v.base)] for v in result.values}
    stored = {
        (index_id, month): value
        for index_id, month, value in AdjustmentIndexValue.objects.filter(index__in=indexes).values_list(
            "index_id", "month", "value"
        )
    }
    issues = []
    for value in result.values:
        index = known[(value.key, value.base)]
        before = _previous_month(value.month)
        previous = stored.get((index.pk, before))
        if previous and abs(value.value / previous - 1) > JUMP_WARNING:
            change = (value.value / previous - 1) * 100
            issues.append(
                _issue(
                    "warning",
                    f"{index.name}: variação de {change:.1f}% de {month_label(before)} para {month_label(value.month)}",
                    value.origin,
                    index.name,
                )
            )
    return issues


def _finish(publication, status, summary, issues) -> IndexPublication:
    publication.status = status
    publication.summary = summary
    publication.issues = issues
    publication.finished_at = timezone.now()
    publication.save()
    log = logger.info if status == IndexPublication.GRAVADO else logger.warning
    log("%s: %s - %s", publication, publication.get_status_display().lower(), summary)
    return publication


# ----------------------------------------------------------------------
# Drenagem (chamada pelo app workers)
# ----------------------------------------------------------------------


def drain(should_stop: Callable[[], bool] = lambda: False) -> int:
    done = 0
    while not should_stop():
        publication = claim_next()
        if publication is None:
            break
        run_publication(publication)
        done += 1
    return done
