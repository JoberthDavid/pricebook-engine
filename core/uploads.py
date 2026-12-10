"""
Envio de arquivos de qualquer fonte, por uma tela só (admin › Arquivos ›
"Enviar arquivos").

O core não conhece as fontes: cada app de fonte registra, no seu
AppConfig.ready, o que fazer com os arquivos que chegam para ele:

    from core import uploads

    uploads.register(uploads.Source(
        kind=core.models.ANP,               # a fonte (core.models.KINDS)
        label="Preços ANP de asfaltos",
        receive=receber,                    # list[Received] -> Outcome
        status=situacao,                    # File -> Status | None
        reprocess=reprocessar,              # File -> bool
        help="Planilhas da ANP por UF e por região.",
    ))

A tela abre os .zip (os arquivos de dentro, em qualquer pasta) antes de
entregar à fonte. Gravar o arquivo no core (core.files.store), conferir
o conteúdo e pôr na fila é com a fonte.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field

from core.models import File


@dataclass(frozen=True)
class Received:
    name: str
    content: bytes


@dataclass
class Outcome:
    queued: list[str] = field(default_factory=list)  # arquivos gravados e na fila
    refused: list[tuple[str, str]] = field(default_factory=list)  # (arquivo, motivo)
    ignored: list[tuple[str, str]] = field(default_factory=list)  # (arquivo, motivo)

    def extend(self, other: Outcome) -> None:
        self.queued += other.queued
        self.refused += other.refused
        self.ignored += other.ignored


@dataclass(frozen=True)
class Status:
    state: str  # já em texto: "Na fila", "Gravado", "Recusado"...
    detail: str = ""
    url: str = ""  # página do processamento no admin


@dataclass(frozen=True)
class Source:
    kind: str
    label: str
    receive: Callable[[list[Received]], Outcome]
    status: Callable[[File], Status | None] | None = None
    reprocess: Callable[[File], bool] | None = None
    help: str = ""


_sources: dict[str, Source] = {}


def register(source: Source) -> None:
    _sources[source.kind] = source


def sources() -> dict[str, Source]:
    return dict(_sources)


def get(kind: str) -> Source | None:
    return _sources.get(kind)


def expand(name: str, content: bytes) -> list[Received]:
    """Um arquivo vira [Received]; um .zip vira os arquivos de dentro (sem pastas e sem lixo do macOS)."""
    if not name.lower().endswith(".zip"):
        return [Received(name, content)]
    received = []
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        for info in sorted(archive.infolist(), key=lambda i: i.filename):
            base = info.filename.rsplit("/", 1)[-1]
            if info.is_dir() or base.startswith(".") or info.filename.startswith("__MACOSX/"):
                continue
            received.append(Received(base, archive.read(info)))
    return received


def receive(kind: str, uploaded: list[tuple[str, bytes]]) -> Outcome:
    """Abre os zips e entrega os arquivos à fonte."""
    source = _sources[kind]
    outcome = Outcome()
    files: list[Received] = []
    for name, content in uploaded:
        try:
            files += expand(name, content)
        except zipfile.BadZipFile:
            outcome.refused.append((name, "zip corrompido"))
    if files:
        outcome.extend(source.receive(files))
    elif not outcome.refused:
        outcome.refused.append(("", "nenhum arquivo encontrado"))
    return outcome


def status(record: File) -> Status | None:
    source = _sources.get(record.kind)
    return source.status(record) if source and source.status else None


def reprocess(record: File) -> bool:
    source = _sources.get(record.kind)
    return bool(source and source.reprocess and source.reprocess(record))
