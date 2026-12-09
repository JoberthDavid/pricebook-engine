"""
Envio de todos os arquivos de uma data-base de uma vez (fase 9b).

`plan_upload` identifica cada arquivo pelo conteúdo (parsers.registry
.identify) e confere tudo antes de gravar qualquer coisa:

- o arquivo é .xlsx ou .pdf e foi reconhecido;
- metodologia, UF e data-base do conteúdo batem com as informadas;
- não há dois arquivos do mesmo tipo e sistema, nem no envio nem no
  banco (restrição unique_file do SourceFile).

Relatórios reconhecidos que o sistema não ingere (Encargos Sociais,
Origem de Preços) são ignorados e listados. Se houver qualquer erro,
nada é gravado (tudo ou nada); quem grava é o admin, com o plano pronto.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from core.models import SourceFile
from parsers import formats, registry
from parsers.base import Identification, ReadError


@dataclass
class PlannedFile:
    name: str
    identification: Identification
    uploaded: object  # UploadedFile do Django

    @property
    def key(self) -> tuple[str, date, str, str]:
        i = self.identification
        return (i.methodology, i.data_base, i.type_system, i.type_file)


@dataclass
class UploadPlan:
    to_create: list[PlannedFile] = field(default_factory=list)
    ignored: list[tuple[str, str]] = field(default_factory=list)  # (arquivo, motivo)
    errors: list[tuple[str, str]] = field(default_factory=list)  # (arquivo, problema)

    @property
    def ok(self) -> bool:
        return not self.errors and bool(self.to_create)


def plan_upload(files, *, methodology: str, uf: str, data_base: date) -> UploadPlan:
    plan = UploadPlan()
    for uploaded in files:
        name = uploaded.name
        if not name.lower().endswith((".xlsx", ".pdf")):
            plan.errors.append((name, "só arquivos .xlsx e .pdf são aceitos"))
            continue
        uploaded.seek(0)
        content = uploaded.read()
        uploaded.seek(0)
        if formats.detect(content) is None:
            plan.errors.append((name, "não foi possível ler o arquivo: o conteúdo não é xlsx nem PDF"))
            continue
        try:
            identification = registry.identify(content)
        except ReadError as error:
            plan.errors.append((name, f"não foi possível ler o arquivo: {error}"))
            continue

        if identification is None:
            plan.errors.append((name, "arquivo não reconhecido como relatório de uma metodologia suportada"))
            continue
        if identification.ignored:
            plan.ignored.append((name, identification.ignored))
            continue
        if not identification.ingestible:
            plan.errors.append((name, f"{identification.report or 'relatório'}: tipo de arquivo não reconhecido"))
            continue

        problems = []
        if identification.methodology != methodology:
            problems.append(f"metodologia {identification.methodology}, mas foi informada {methodology}")
        if identification.uf is None:
            problems.append("o cabeçalho não informa a UF")
        elif identification.uf != uf:
            problems.append(f"UF {identification.uf} no cabeçalho, mas foi informada {uf}")
        if identification.data_base is None:
            problems.append("o cabeçalho não informa o mês e o ano")
        elif identification.data_base != data_base:
            problems.append(
                f"data-base {identification.data_base:%m/%Y} no cabeçalho, mas foi informada {data_base:%m/%Y}"
            )
        if problems:
            plan.errors.append((name, f"{identification.report}: " + "; ".join(problems)))
            continue

        plan.to_create.append(PlannedFile(name, identification, uploaded))

    seen: dict[tuple, str] = {}
    for planned in plan.to_create:
        if planned.key in seen:
            plan.errors.append(
                (planned.name, f"{planned.identification.report}: repetido no envio (igual a {seen[planned.key]})")
            )
        else:
            seen[planned.key] = planned.name

    for planned in plan.to_create:
        m, d, system, type_file = planned.key
        if SourceFile.objects.filter(methodology=m, data_base=d, type_system=system, type_file=type_file).exists():
            plan.errors.append((planned.name, f"{planned.identification.report}: já existe para esta data-base"))

    if not plan.to_create and not plan.errors:
        plan.errors.append(("", "nenhum arquivo para processar"))
    return plan


def create_source_files(plan: UploadPlan, *, uf: str) -> list[SourceFile]:
    """Cria os SourceFile do plano (o upload para o S3 acontece no save)."""
    created = []
    for planned in plan.to_create:
        i = planned.identification
        planned.uploaded.seek(0)
        source_file = SourceFile(
            methodology=i.methodology,
            uf=uf,
            type_system=i.type_system,
            type_file=i.type_file,
            data_base=i.data_base,
            source_file=planned.uploaded,
        )
        source_file.save()
        created.append(source_file)
    return created
