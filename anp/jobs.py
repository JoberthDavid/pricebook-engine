"""
Fila de processamento das planilhas de preços ANP, no banco de dados.

Como em indices.jobs, a fila é a própria tabela: `PricePublication`.

    admin ──store──────────▶ publicação "na fila" (NF)
    worker ──claim_next────▶ "em andamento" (AN)
           ──run_publication▶ gravado (OK) / recusado (RE) / falha (FA)

Regras da gravação:

- Cada nome de produto da planilha precisa ter uma grafia cadastrada.
  Se algum não tiver, a planilha inteira é recusada e o resumo lista os
  nomes: cadastre a grafia no produto (ou crie o produto) e reprocesse.
- Qualquer erro do leitor recusa a planilha; nada é gravado. Duas
  grafias do mesmo produto com preço no mesmo mês e local também.
- Mês ainda sem preço é gravado. Mês com outro preço é atualizado e a
  mudança fica em AsphaltPriceRevision (a ANP reprocessa os dados
  preliminares). Célula sem preço ("-" ou "***") não apaga um preço já
  gravado.
"""

from __future__ import annotations

import io
import logging
import zipfile
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

import workers
from core import files, uploads
from core.models import ANP
from anp.models import (
    AsphaltPrice,
    AsphaltPriceRevision,
    AsphaltProduct,
    AsphaltProductAlias,
    PricePublication,
    month_label,
)
from parsers_anp import reader

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(hours=1)
SPREADSHEETS = (".xlsx", ".xls")


# ----------------------------------------------------------------------
# Envio
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class Upload:
    name: str
    publication: PricePublication | None  # None quando recusado no envio
    message: str = ""


def expand(name: str, content: bytes) -> list[tuple[str, bytes]]:
    """Uma planilha vira [(nome, conteúdo)]; um .zip vira as planilhas que ele tem (em qualquer pasta)."""
    if not name.lower().endswith(".zip"):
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
    """Grava uma planilha como publicação e coloca na fila. Conteúdo repetido é recusado."""
    if not name.lower().endswith(SPREADSHEETS):
        return Upload(name, None, "não é uma planilha .xlsx ou .xls")
    stored = files.store(ANP, name, content)
    if not stored.ok:
        return Upload(name, None, stored.message)
    publication = PricePublication.objects.create(upload=stored.file)
    transaction.on_commit(workers.notify)
    return Upload(name, publication)


def store_many(name: str, content: bytes) -> list[Upload]:
    try:
        files = expand(name, content)
    except zipfile.BadZipFile:
        return [Upload(name, None, "zip corrompido")]
    return [store(file_name, file_content) for file_name, file_content in files]


def enqueue(publication: PricePublication) -> bool:
    """Coloca de novo na fila (reprocessar). False se já está na fila ou em andamento."""
    if publication.status in PricePublication.ACTIVE:
        return False
    publication.status = PricePublication.NA_FILA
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


def publication_of(record) -> PricePublication | None:
    try:
        return record.anp_publication
    except PricePublication.DoesNotExist:
        return None


def status(record) -> "uploads.Status | None":
    publication = publication_of(record)
    if publication is None:
        return None
    url = reverse("admin:anp_pricepublication_change", args=[publication.pk])
    return uploads.Status(publication.get_status_display(), publication.summary, url)


def reprocess(record) -> bool:
    publication = publication_of(record)
    return publication is not None and enqueue(publication)


def source() -> "uploads.Source":
    return uploads.Source(
        kind=ANP,
        label="Preços ANP de asfaltos",
        receive=receive,
        status=status,
        reprocess=reprocess,
        help="Planilhas de preços de distribuição de produtos asfálticos da ANP, por UF e por região (.xlsx).",
    )


# ----------------------------------------------------------------------
# Escolher o próximo
# ----------------------------------------------------------------------


def release_stale(now=None) -> int:
    now = now or timezone.now()
    stale = PricePublication.objects.filter(status=PricePublication.EM_ANDAMENTO, started_at__lt=now - STALE_AFTER)
    return stale.update(
        status=PricePublication.FALHA,
        finished_at=now,
        summary="processamento interrompido: em andamento por tempo demais sem terminar",
    )


def claim_next(now=None) -> PricePublication | None:
    release_stale(now)
    with transaction.atomic():
        publication = (
            PricePublication.objects.select_for_update(skip_locked=True)
            .filter(status=PricePublication.NA_FILA)
            .order_by("pk")
            .first()
        )
        if publication is None:
            return None
        publication.status = PricePublication.EM_ANDAMENTO
        publication.started_at = now or timezone.now()
        publication.save(update_fields=["status", "started_at"])
        return publication


# ----------------------------------------------------------------------
# Processar
# ----------------------------------------------------------------------


def _issue(severity: str, message: str, origin=None, subject=None) -> dict:
    return {"severity": severity, "message": message, "origin": str(origin) if origin else "", "subject": subject or ""}


def products_by_label() -> dict[str, AsphaltProduct]:
    return {alias.normalized_label: alias.product for alias in AsphaltProductAlias.objects.select_related("product")}


def run_publication(publication: PricePublication) -> PricePublication:
    try:
        result = reader.read(files.read(publication.upload), sheet_name="Relatorio")
    except Exception as exc:  # planilha corrompida, storage fora do ar
        logger.exception("falha ao ler %s", publication)
        return _finish(publication, PricePublication.FALHA, f"falha ao ler o arquivo: {exc}", [])

    issues = [_issue(i.severity, i.message, i.origin, i.subject) for i in result.issues]
    publication.scope = result.scope or ""
    publication.values_count = len(result.values)
    publication.missing_count = result.missing
    if result.months:
        publication.first_month, publication.last_month = result.months[0], result.months[-1]
    if not result.ok:
        return _finish(publication, PricePublication.RECUSADO, f"{len(result.errors)} erro(s) na leitura", issues)

    known = products_by_label()
    unknown = sorted({v.label for v in result.values if v.key not in known})
    if unknown:
        issues += [_issue("error", f"produto não cadastrado: {label}", subject=label) for label in unknown]
        return _finish(publication, PricePublication.RECUSADO, f"produtos sem cadastro: {'; '.join(unknown)}", issues)

    by_product = defaultdict(dict)
    conflicts = []
    for value in result.values:
        product = known[value.key]
        slot = (value.locality, value.month)
        if slot in by_product[product]:
            conflicts.append(
                _issue(
                    "error",
                    f"{product}: dois preços para {value.locality} em {month_label(value.month)} "
                    f"(grafias diferentes do mesmo produto)",
                    value.origin,
                    product.name,
                )
            )
        by_product[product][slot] = value.price
    if conflicts:
        return _finish(publication, PricePublication.RECUSADO, f"{len(conflicts)} conflito(s)", issues + conflicts)

    with transaction.atomic():
        new, revised = _save(publication, result.scope, by_product)
    publication.new_values, publication.revised_values = new, revised
    scope = "por UF" if result.scope == reader.STATE else "por região"
    summary = (
        f"{len(result.values)} preços {scope} de {month_label(publication.first_month)} a "
        f"{month_label(publication.last_month)}: {new} novos, {revised} revisados, {result.missing} sem preço"
    )
    return _finish(publication, PricePublication.GRAVADO, summary, issues)


def _save(publication, scope, by_product) -> tuple[int, int]:
    new = revised = 0
    now = timezone.now()
    for product, prices in by_product.items():
        stored = {
            (row.locality, row.month): row for row in AsphaltPrice.objects.filter(product=product, scope=scope)
        }
        create, update, revisions = [], [], []
        for (locality, month), price in prices.items():
            row = stored.get((locality, month))
            if row is None:
                create.append(
                    AsphaltPrice(
                        product=product, scope=scope, locality=locality, month=month, price=price,
                        publication=publication,
                    )  # fmt: skip
                )
            elif row.price != price:
                revisions.append(
                    AsphaltPriceRevision(
                        product=product, scope=scope, locality=locality, month=month, old_price=row.price,
                        new_price=price, publication=publication, revised_at=now,
                    )  # fmt: skip
                )
                row.price, row.publication = price, publication
                update.append(row)
        AsphaltPrice.objects.bulk_create(create, batch_size=2000)
        AsphaltPrice.objects.bulk_update(update, ["price", "publication"], batch_size=2000)
        AsphaltPriceRevision.objects.bulk_create(revisions, batch_size=2000)
        new += len(create)
        revised += len(revisions)
    return new, revised


def _finish(publication, status, summary, issues) -> PricePublication:
    publication.status = status
    publication.summary = summary
    publication.issues = issues
    publication.finished_at = timezone.now()
    publication.save()
    log = logger.info if status == PricePublication.GRAVADO else logger.warning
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
