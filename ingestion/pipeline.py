"""
Caminho novo de processamento: parser registrado + gravação.

    bytes do arquivo ──▶ formato (xlsx/pdf) ──▶ registry.get(...).parse() ──▶ ParseResult
                                                       │ erros? recusa, nada é gravado
                                                       ▼
                                   transaction.atomic(): writers ──▶ banco

É o único caminho desde a fase 7, que removeu o processamento antigo com
pandas.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace

from django.db import transaction

from sicro.models import SourceFile
from ingestion import history, writers
from ingestion.models import IngestionRun
from parsers import formats, registry
from parsers.base import ParseContext
from structures.graph import CompositionGraph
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
    compositions: int = 0
    inputs: int = 0
    skipped_compositions: int = 0
    warnings: tuple[ParseIssue, ...] = field(default_factory=tuple)

    def __str__(self) -> str:
        if self.compositions:
            counts = f"{self.compositions} composições, {self.inputs} insumos"
            if self.skipped_compositions:
                counts += f", {self.skipped_compositions} composição(ões) ignorada(s)"
        else:
            counts = (
                f"{self.items} itens, {self.descriptions} descrições, "
                f"{self.monetary_values} valores monetários"
            )
        return f"{self.source_file}: {counts}, {len(self.warnings)} aviso(s)"


def parse(content: bytes, source_file: SourceFile, *, derive_missing_quantity: bool = False) -> ParseResult:
    file_format = formats.detect(content)
    if file_format is None:
        raise IngestionRefused(
            source_file, (ParseIssue.error("o arquivo não é xlsx nem PDF (conteúdo não reconhecido)"),)
        )
    parser = registry.get(source_file.methodology, source_file.type_file, file_format)
    context = ParseContext(
        methodology=source_file.methodology,
        type_file=source_file.type_file,
        uf=source_file.uf,
        type_system=source_file.type_system,
        data_base=source_file.data_base,
        derive_missing_quantity=derive_missing_quantity,
    )
    return parser.parse(content, context)


def ingest(result: ParseResult, source_file: SourceFile) -> IngestReport:
    """Grava um resultado sem erros. Tudo ou nada."""
    if not result.ok:
        raise IngestionRefused(source_file, result.errors)
    if result.compositions:
        return _ingest_analytic(result, source_file)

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


def _ingest_analytic(result: ParseResult, source_file: SourceFile) -> IngestReport:
    lookups = writers.load_analytic_lookups(source_file)
    missing = writers.missing_by_composition(result, lookups)
    skipped_warnings: tuple[ParseIssue, ...] = ()
    if missing and not result.skip_bad_compositions:
        raise IngestionRefused(source_file, tuple(issue for issues in missing.values() for issue in issues))
    if missing:
        # Pula as composições com referência ausente da data-base (PDF).
        skipped_warnings = tuple(
            ParseIssue.warning(f"composição {code} ignorada: {issue.message}", origin=issue.origin, subject=code)
            for code, issues in missing.items()
            for issue in issues
        )
        kept = tuple(c for c in result.compositions if c.code not in missing)
        if not kept:
            raise IngestionRefused(source_file, tuple(issue for issues in missing.values() for issue in issues))
        result = replace(result, compositions=kept)

    # Ciclo entre composições vira aviso, não recusa: o caminho antigo não
    # verifica, e recusar mudaria quais arquivos são aceitos.
    cycles = tuple(
        ParseIssue.warning("ciclo entre composições: " + " → ".join(cycle))
        for cycle in CompositionGraph(result.compositions).find_cycles()
    )

    with transaction.atomic():
        counts = writers.write_analytic(result, source_file, lookups)

    return IngestReport(
        source_file=str(source_file),
        type_file=result.type_file,
        compositions=counts.compositions,
        inputs=sum(counts.inputs.values()),
        skipped_compositions=len(result.skipped) + len(missing),
        warnings=result.warnings + skipped_warnings + cycles,
    )


def process(content: bytes, source_file: SourceFile, run: IngestionRun | None = None) -> IngestReport:
    """
    Lê, confere e grava. Registra no log e no histórico do banco
    (ingestion.history) o relatório ou os erros. `run` é o item da fila
    que está sendo processado (ingestion.jobs); sem ele, um registro novo
    é criado.
    """
    run = history.start(source_file, run)
    try:
        derive = bool(run.derive_missing_quantity)
        report = ingest(parse(content, source_file, derive_missing_quantity=derive), source_file)
    except IngestionRefused as refused:
        logger.error("%s", refused)
        for issue in refused.issues[:LOGGED_ISSUES]:
            logger.error("  %s", issue)
        if len(refused.issues) > LOGGED_ISSUES:
            logger.error("  ... mais %d erro(s)", len(refused.issues) - LOGGED_ISSUES)
        history.finish(run, IngestionRun.RECUSADO, summary=str(refused), issues=refused.issues, refused=True)
        raise
    except Exception as error:
        history.finish(
            run,
            IngestionRun.FALHA,
            summary=f"{type(error).__name__}: {error}",
            issues=(ParseIssue.error(f"falha inesperada: {type(error).__name__}: {error}"),),
            refused=True,
        )
        raise
    logger.info("%s", report)
    for issue in report.warnings[:LOGGED_ISSUES]:
        logger.warning("  %s", issue)
    history.finish(
        run,
        IngestionRun.PARCIAL if report.skipped_compositions else IngestionRun.GRAVADO,
        summary=str(report),
        issues=report.warnings,
        counts=dict(
            items=report.items,
            monetary_values=report.monetary_values,
            compositions=report.compositions,
            inputs=report.inputs,
            skipped_compositions=report.skipped_compositions,
        ),
    )
    return report


def refuse_without_parsing(source_file: SourceFile, message: str, run: IngestionRun | None = None) -> None:
    """Recusa registrada no histórico sem ler o arquivo (ex.: faltam os sintéticos)."""
    run = history.start(source_file, run)
    issue = ParseIssue.error(message)
    history.finish(run, IngestionRun.RECUSADO, summary=f"{source_file}: {message}", issues=(issue,), refused=True)
