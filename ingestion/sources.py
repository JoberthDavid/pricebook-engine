"""
O SICRO na tela única de envio (admin › Arquivos › "Enviar arquivos",
core.uploads).

Os arquivos são identificados pelo conteúdo (metodologia, UF e
data-base vêm do cabeçalho) e agrupados por data-base. Cada data-base
passa pelo plano de envio (ingestion.upload.plan_upload). Tudo ou nada:
com qualquer problema, nenhum arquivo do envio é gravado; com tudo em
ordem, os arquivos são gravados (core) e cada data-base entra na fila,
sintéticos antes do analítico.
"""

from __future__ import annotations

from collections import defaultdict

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.urls import reverse

from core import uploads
from core.models import SICRO
from ingestion import jobs, upload
from ingestion.models import IngestionRun
from parsers import formats, registry
from parsers.base import ReadError
from sicro.models import SourceFile


def _group(received) -> tuple[dict, uploads.Outcome]:
    """{(metodologia, UF, data-base): [arquivos]} e os que nem chegam a ter data-base."""
    groups = defaultdict(list)
    outcome = uploads.Outcome()
    for item in received:
        name = item.name
        if not name.lower().endswith((".xlsx", ".pdf")) or formats.detect(item.content) is None:
            outcome.refused.append((name, "o SICRO só aceita relatórios .xlsx e .pdf"))
            continue
        try:
            found = registry.identify(item.content)
        except ReadError as error:
            outcome.refused.append((name, f"não foi possível ler o arquivo: {error}"))
            continue
        if found is None:
            outcome.refused.append((name, "arquivo não reconhecido como relatório do SICRO"))
        elif found.ignored:
            outcome.ignored.append((name, found.ignored))
        elif not found.ingestible:
            outcome.refused.append((name, f"{found.report or 'relatório'}: tipo de arquivo não reconhecido"))
        elif found.uf is None or found.data_base is None:
            outcome.refused.append((name, f"{found.report}: o cabeçalho não informa a UF e o mês"))
        else:
            groups[(found.methodology, found.uf, found.data_base)].append(SimpleUploadedFile(name, item.content))
    return groups, outcome


def receive(received) -> uploads.Outcome:
    """Tudo ou nada: com qualquer problema, em qualquer data-base, nenhum arquivo é gravado."""
    groups, outcome = _group(received)
    plans = []
    for (methodology, uf, data_base), files in sorted(groups.items(), key=lambda g: (g[0][2], g[0][1])):
        plan = upload.plan_upload(files, methodology=methodology, uf=uf, data_base=data_base)
        outcome.ignored += plan.ignored
        outcome.refused += [(name, problem) for name, problem in plan.errors if name or not plan.ignored]
        plans.append((methodology, uf, data_base, plan))
    if outcome.refused or not any(plan.to_create for *_, plan in plans):
        if not outcome.refused:
            outcome.refused.append(("", "nenhum arquivo para processar"))
        return outcome
    with transaction.atomic():  # arquivos e fila juntos: ou tudo, ou nada
        for methodology, uf, data_base, plan in plans:
            upload.create_source_files(plan, uf=uf)
            jobs.enqueue_data_base(methodology, data_base)
            outcome.queued += [planned.name for planned in plan.to_create]
    return outcome


def source_file_of(record) -> SourceFile | None:
    try:
        return record.sicro_source_file
    except SourceFile.DoesNotExist:
        return None


def status(record) -> uploads.Status | None:
    source_file = source_file_of(record)
    if source_file is None:
        return None
    run = IngestionRun.objects.filter(source_file=source_file).order_by("-pk").first()
    if run is None:
        return uploads.Status("Não processado", "", reverse("admin:sicro_sourcefile_change", args=[source_file.pk]))
    return uploads.Status(
        run.get_outcome_display(), run.summary, reverse("admin:ingestion_ingestionrun_change", args=[run.pk])
    )


def reprocess(record) -> bool:
    source_file = source_file_of(record)
    return source_file is not None and jobs.enqueue_file(source_file) is not None


def source() -> uploads.Source:
    return uploads.Source(
        kind=SICRO,
        label="SICRO",
        receive=receive,
        status=status,
        reprocess=reprocess,
        help=(
            "relatórios de uma ou mais data-bases (.xlsx ou .pdf); UF, mês e tipo são lidos do conteúdo. "
            "Encargos Sociais e Origem de Preços são ignorados."
        ),
    )
