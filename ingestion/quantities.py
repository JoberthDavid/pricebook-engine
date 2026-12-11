"""
Composições do analítico ignoradas por quantidade em branco.

O analítico em PDF do SICRO traz linhas de insumo sem a quantidade, com
os custos impressos (DF 01/2017: 26 linhas em 15 composições). A leitura
normal ignora a composição inteira ("coluna 'quantidade' vazia"). Aqui:

- `candidates(source_file)`: as composições ignoradas por isso no último
  processamento, fora as em que a linha sem quantidade é de equipamento
  (a quantidade do equipamento não sai do custo da linha);
- `retry(source_file)`: põe o analítico de novo na fila com
  `derive_missing_quantity`: a quantidade em branco passa a ser custo
  total ÷ custo unitário da linha (parsers_sicro.pdf_analytic). Quando
  dá certo, a composição é gravada e fica um aviso com a conta; quando
  não dá, ela continua ignorada e o erro registra a tentativa e o motivo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from core.models import File
from ingestion import jobs
from ingestion.models import IngestionIssue, IngestionRun
from sicro.models import SourceFile
from structures.choices import ANALITICO

_MISSING = re.compile(
    r"^composição (?P<composition>\d{7}) ignorada: composição \d{7}, "
    r"(?P<noun>.+?) (?P<input>\S+): coluna 'quantidade' vazia$"
)
EQUIPMENT = "equipamento"


@dataclass(frozen=True)
class Candidates:
    run: IngestionRun | None
    compositions: dict[str, list[str]]  # composição -> insumos sem quantidade
    equipment_only: set[str]  # composições em que só falta quantidade de equipamento

    @property
    def lines(self) -> int:
        return sum(len(inputs) for inputs in self.compositions.values())


def last_finished_run(source_file: SourceFile) -> IngestionRun | None:
    return (
        IngestionRun.objects.filter(source_file=source_file, finished_at__isnull=False)
        .exclude(outcome__in=IngestionRun.ACTIVE)
        .order_by("-pk")
        .first()
    )


def candidates(source_file: SourceFile) -> Candidates:
    run = last_finished_run(source_file)
    compositions: dict[str, list[str]] = {}
    equipment: set[str] = set()
    if run is not None:
        issues = IngestionIssue.objects.filter(run=run, message__contains="coluna 'quantidade' vazia")
        for message in issues.values_list("message", flat=True):
            match = _MISSING.match(message)
            if match is None:  # já tentado ("...; tentativa de calcular ...") ou outro formato
                continue
            if match["noun"] == EQUIPMENT:
                equipment.add(match["composition"])
                continue
            compositions.setdefault(match["composition"], []).append(f"{match['noun']} {match['input']}")
    return Candidates(run, compositions, equipment - set(compositions))


def eligible(source_file: SourceFile) -> str | None:
    """Por que o arquivo não serve para a correção (None: serve)."""
    if source_file.type_file != ANALITICO:
        return "não é o analítico"
    if source_file.upload_id is None or not File.objects.filter(pk=source_file.upload_id).exists():
        return "sem o arquivo enviado"
    if source_file.file_format != "pdf":
        return "não é PDF (a correção é do analítico em PDF)"
    return None


def retry(source_file: SourceFile) -> IngestionRun | None:
    """Põe o analítico na fila com a quantidade em branco calculada pelo custo da linha."""
    return jobs.enqueue_file(source_file, derive_missing_quantity=True)
