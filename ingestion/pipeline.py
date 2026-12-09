"""
Caminho novo de processamento: parser registrado + gravação.

    bytes do arquivo ──▶ registry.get(...).parse() ──▶ ParseResult
                                                       │ erros? recusa, nada é gravado
                                                       ▼
                                   transaction.atomic(): writers ──▶ banco

A escolha entre este caminho e o antigo é feita por tipo de arquivo em
`settings.PRICEBOOK_NEW_PIPELINE` (ver ingestion/tasks.py).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction

from core.models import SourceFile
from ingestion import writers
from parsers import registry
from parsers.base import ParseContext
from structures.result import ParseIssue, ParseResult

logger = logging.getLogger(__name__)

# Problemas mostrados no log quando o arquivo é recusado. O resultado
# completo continua em IngestionRefused.issues.
LOGGED_ISSUES = 50


class IngestionRefused(Exception):
    """O arquivo tem erros; nada foi gravado."""

    def __init__(self, source_file: SourceFile, issues: tuple[ParseIssue, ...]):
        self.source_file = source_file
        self.issues = issues
        super().__init__(f"{source_file}: {len(issues)} erro(s); nada foi gravado")


@dataclass(frozen=True)
class IngestReport:
    source_file: str
    type_file: str
    items: int = 0
    descriptions: int = 0
    monetary_values: int = 0
    warnings: tuple[ParseIssue, ...] = field(default_factory=tuple)

    def __str__(self) -> str:
        return (
            f"{self.source_file}: {self.items} itens, {self.descriptions} descrições, "
            f"{self.monetary_values} valores monetários, {len(self.warnings)} aviso(s)"
        )


def parse(content: bytes, source_file: SourceFile) -> ParseResult:
    parser = registry.get(source_file.methodology, source_file.type_file)
    context = ParseContext(
        methodology=source_file.methodology,
        type_file=source_file.type_file,
        uf=source_file.uf,
        type_system=source_file.type_system,
        data_base=source_file.data_base,
        reader=getattr(settings, "PRICEBOOK_READER", "calamine"),
    )
    return parser.parse(content, context)


def ingest(result: ParseResult, source_file: SourceFile) -> IngestReport:
    """Grava um resultado sem erros. Tudo ou nada."""
    if not result.ok:
        raise IngestionRefused(source_file, result.errors)
    if result.compositions:
        # O analítico entra na fase 6.
        raise NotImplementedError("a gravação de composições ainda não passa pelo caminho novo")

    with transaction.atomic():
        counts = writers.write_synthetic(result, source_file)

    return IngestReport(
        source_file=str(source_file),
        type_file=result.type_file,
        items=counts.items,
        descriptions=counts.descriptions,
        monetary_values=counts.monetary_values,
        warnings=result.warnings,
    )


def process(content: bytes, source_file: SourceFile) -> IngestReport:
    """Lê, confere e grava. Registra no log o relatório ou os erros."""
    result = parse(content, source_file)
    try:
        report = ingest(result, source_file)
    except IngestionRefused as refused:
        logger.error("%s", refused)
        for issue in refused.issues[:LOGGED_ISSUES]:
            logger.error("  %s", issue)
        if len(refused.issues) > LOGGED_ISSUES:
            logger.error("  ... mais %d erro(s)", len(refused.issues) - LOGGED_ISSUES)
        raise
    logger.info("%s", report)
    for issue in report.warnings[:LOGGED_ISSUES]:
        logger.warning("  %s", issue)
    return report


def uses_new_pipeline(type_file: str) -> bool:
    return type_file in getattr(settings, "PRICEBOOK_NEW_PIPELINE", ())
