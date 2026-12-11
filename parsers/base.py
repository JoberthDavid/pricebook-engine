"""
Contrato de um parser (docs/arquitetura-parser.md, 5.1).

Um parser recebe os bytes do arquivo e o contexto do upload e devolve um
`ParseResult`. Não toca no banco e não levanta exceção por problema de
dado: os problemas vão em `ParseResult.issues`. Exceção fica para falha
de leitura (`ReadError`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

from structures.result import ParseResult


@dataclass(frozen=True, slots=True)
class ParseContext:
    methodology: str  # SC / SN
    type_file: str  # AN / SI / MA / MO / EQ
    uf: str
    type_system: str  # ON / DS / NA
    data_base: date
    sheet_name: str | None = None  # None: a primeira planilha
    # Analítico em PDF: linha de insumo sem quantidade (fora equipamentos)
    # tem a quantidade calculada pelo custo total ÷ custo unitário da linha.
    derive_missing_quantity: bool = False


@runtime_checkable
class Parser(Protocol):
    methodology: str
    type_file: str

    def parse(self, content: bytes, context: ParseContext) -> ParseResult: ...


@dataclass(frozen=True, slots=True)
class Identification:
    """
    O que o conteúdo de um arquivo diz sobre ele (fase 9b): metodologia,
    tipo, sistema, UF e data-base. `ignored` explica um arquivo
    reconhecido que o sistema não ingere (por exemplo, Encargos Sociais).
    Campos que o arquivo não informa ficam `None`.
    """

    methodology: str | None
    type_file: str | None = None
    type_system: str | None = None
    uf: str | None = None
    data_base: date | None = None
    report: str = ""  # nome do relatório, para mensagens
    ignored: str | None = None

    @property
    def ingestible(self) -> bool:
        return self.ignored is None and self.type_file is not None


class ReadError(Exception):
    """O arquivo não pôde ser lido (corrompido, formato desconhecido…)."""


class SheetNotFound(ReadError):
    def __init__(self, sheet: str, available: list[str]):
        self.sheet = sheet
        self.available = available
        super().__init__(f"planilha {sheet!r} não existe no arquivo; disponíveis: {', '.join(available)}")
