"""
Histórico de processamento no banco (IngestionRun e IngestionIssue).

Cada processamento de um arquivo vira um IngestionRun, gravado também
quando o arquivo é recusado ou o processamento falha. Os problemas vão
para IngestionIssue, com o código do item, para serem filtrados no admin.

O histórico é gravado fora da transação da ingestão. Assim, uma recusa
desfaz a gravação dos dados, mas o registro do motivo fica.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from django.utils import timezone

from sicro.models import SourceFile
from ingestion.models import IngestionIssue, IngestionRun
from structures.result import ParseIssue

# Primeiro código citado na mensagem: o item do problema. O segundo, se
# houver, é o código citado (o insumo de uma composição, por exemplo).
_CODE = re.compile(r"(?<![\w.,])(?:[EAPM]\d{4}|\d{7})(?![\w,])")

_ITEM_KIND = {
    "SI": IngestionIssue.COMPOSICAO,
    "AN": IngestionIssue.COMPOSICAO,
    "MA": IngestionIssue.MATERIAL_,
    "MO": IngestionIssue.MAO_DE_OBRA,
    "EQ": IngestionIssue.EQUIPAMENTO_,
}

# Muitos milhares de problemas num arquivo (uma planilha toda fora do
# formato) não acrescentam informação; o total fica no IngestionRun.
MAX_ISSUES = 20_000


def start(source_file: SourceFile, run: IngestionRun | None = None) -> IngestionRun:
    """
    Marca o início do processamento. Com `run` (um item da fila, já
    "em andamento" pelo worker), usa esse registro; sem ele, cria um.
    """
    if run is None:
        return IngestionRun.objects.create(
            source_file=source_file, outcome=IngestionRun.EM_ANDAMENTO, started_at=timezone.now()
        )
    if run.started_at is None:
        run.started_at = timezone.now()
        run.save(update_fields=["started_at"])
    return run


def finish(
    run: IngestionRun,
    outcome: str,
    *,
    summary: str = "",
    issues: Iterable[ParseIssue] = (),
    refused: bool = False,
    counts: dict | None = None,
) -> IngestionRun:
    issues = tuple(issues)
    run.outcome = outcome
    run.summary = summary
    run.finished_at = timezone.now()
    run.errors = sum(1 for issue in issues if issue.is_error)
    run.warnings = len(issues) - run.errors
    for name, value in (counts or {}).items():
        setattr(run, name, value)
    run.save()
    item_kind = _ITEM_KIND.get(run.source_file.type_file, IngestionIssue.ARQUIVO)
    IngestionIssue.objects.bulk_create(
        [_issue(run, issue, item_kind, refused) for issue in issues[:MAX_ISSUES]],
        batch_size=1000,
    )
    return run


def _issue(run: IngestionRun, issue: ParseIssue, item_kind: str, refused: bool) -> IngestionIssue:
    codes = _CODE.findall(issue.message)
    if issue.subject:
        codes = [issue.subject, *codes]
    if issue.is_error and refused:
        action = IngestionIssue.RECUSA
    elif " ignorad" in issue.message:
        action = IngestionIssue.IGNORADA
    else:
        action = IngestionIssue.AVISO
    return IngestionIssue(
        run=run,
        action=action,
        item_kind=item_kind if codes else IngestionIssue.ARQUIVO,
        code=codes[0] if codes else "",
        related_code=next((code for code in codes[1:] if code != codes[0]), ""),
        location=location(issue),
        message=issue.message,
    )


def location(issue: ParseIssue) -> str:
    if issue.origin is None:
        return ""
    text = f"{issue.origin.sheet}, linha {issue.origin.row}"
    if issue.column:
        text += f", coluna {issue.column}"
    return text[:100]
