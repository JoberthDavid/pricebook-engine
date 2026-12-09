"""
Envio de todos os arquivos de uma data-base de uma vez (fase 9b).

`plan_upload` identifica cada arquivo pelo conteúdo (parsers.registry
.identify) e confere tudo antes de gravar qualquer coisa:

- o arquivo é .xlsx ou .pdf e foi reconhecido;
- metodologia, UF e data-base do conteúdo batem com as informadas;
- não há dois sintéticos do mesmo tipo e sistema para a UF, nem no
  envio nem no banco (restrição unique_synthetic_per_uf);
- o conteúdo não é idêntico (mesmo SHA-256) ao de um arquivo já enviado.

`describe` calcula o que o SourceFile guarda do envio: nome original,
SHA-256 e formato.

Relatórios reconhecidos que o sistema não ingere (Encargos Sociais,
Origem de Preços) são ignorados e listados. O analítico também é
ignorado quando a estrutura do mês já foi ingerida (ou já veio neste
envio): ela é a mesma em todas as UFs e nos dois sistemas, e o banco
guarda um analítico por data-base (unique_analytic_per_data_base). Se houver qualquer erro,
nada é gravado (tudo ou nada); quem grava é o admin, com o plano pronto.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import date

from core.models import SourceFile
from parsers import formats, registry
from parsers.base import Identification, ReadError
from structures.choices import ANALITICO


def describe(content: bytes, name: str) -> dict[str, str]:
    """Campos do SourceFile que vêm do arquivo enviado."""
    return {
        "original_name": name.replace("\\", "/").rsplit("/", 1)[-1][:255],
        "sha256": hashlib.sha256(content).hexdigest(),
        "file_format": formats.detect(content) or "",
    }


def identical_to(sha256: str, *, exclude_pk: int | None = None) -> SourceFile | None:
    """O SourceFile já gravado com o mesmo conteúdo, se houver."""
    found = SourceFile.objects.filter(sha256=sha256)
    if exclude_pk is not None:
        found = found.exclude(pk=exclude_pk)
    return found.first()


@dataclass
class PlannedFile:
    name: str
    identification: Identification
    uploaded: object  # UploadedFile do Django
    details: dict = field(default_factory=dict)  # describe()

    @property
    def is_analytic(self) -> bool:
        return self.identification.type_file == ANALITICO

    def key(self, uf: str) -> tuple:
        """Chave de unicidade do SourceFile (um analítico por mês; sintéticos por UF)."""
        i = self.identification
        if self.is_analytic:
            return (i.methodology, i.data_base, ANALITICO)
        return (i.methodology, i.data_base, uf, i.type_system, i.type_file)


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

        details = describe(content, name)
        existing = identical_to(details["sha256"])
        if existing is not None:
            plan.errors.append((name, f"conteúdo idêntico ao de {existing} (já enviado)"))
            continue

        plan.to_create.append(PlannedFile(name, identification, uploaded, details))

    seen: dict[tuple, str] = {}
    kept: list[PlannedFile] = []
    for planned in plan.to_create:
        key = planned.key(uf)
        if key not in seen:
            seen[key] = planned.name
            kept.append(planned)
        elif planned.is_analytic:
            plan.ignored.append((planned.name, f"a estrutura do mês já está neste envio ({seen[key]})"))
        else:
            plan.errors.append((planned.name, f"{planned.identification.report}: repetido no envio (igual a {seen[key]})"))
    plan.to_create = kept

    kept = []
    for planned in plan.to_create:
        i = planned.identification
        if planned.is_analytic:
            existing = SourceFile.objects.filter(
                methodology=i.methodology, data_base=i.data_base, type_file=ANALITICO
            ).first()
            if existing is not None:
                plan.ignored.append((planned.name, f"a estrutura do mês já foi ingerida ({existing})"))
                continue
        elif SourceFile.objects.filter(
            methodology=i.methodology, data_base=i.data_base, uf=uf, type_system=i.type_system, type_file=i.type_file
        ).exists():
            plan.errors.append((planned.name, f"{i.report}: já existe para esta UF e data-base"))
        kept.append(planned)
    plan.to_create = kept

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
            **planned.details,
        )
        source_file.save()
        created.append(source_file)
    return created
