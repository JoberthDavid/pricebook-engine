"""
Resultado de um parser: registros e problemas encontrados.

O parser não lança exceção por problema de dado. Ele acumula
`ParseIssue` e segue até o fim, para que um único processamento mostre
todos os problemas do arquivo. Exceção fica para falha de leitura
(arquivo corrompido, formato desconhecido).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from structures.records import (
        CompositionRecord,
        ItemRecord,
        MonetaryValueRecord,
        SourceRef,
    )

ERROR = "error"
WARNING = "warning"
_SEVERITIES = (ERROR, WARNING)


@dataclass(frozen=True, slots=True)
class ParseIssue:
    severity: str  # "error" | "warning"
    message: str
    origin: SourceRef | None = None
    column: str | None = None
    subject: str | None = None  # código do item a que o problema se refere, quando conhecido

    def __post_init__(self) -> None:
        if self.severity not in _SEVERITIES:
            raise ValueError(f"severidade inválida: {self.severity!r}")

    @classmethod
    def error(
        cls, message: str, *, origin: SourceRef | None = None, column: str | None = None, subject: str | None = None
    ) -> ParseIssue:
        return cls(ERROR, message, origin, column, subject)

    @classmethod
    def warning(
        cls, message: str, *, origin: SourceRef | None = None, column: str | None = None, subject: str | None = None
    ) -> ParseIssue:
        return cls(WARNING, message, origin, column, subject)

    @property
    def is_error(self) -> bool:
        return self.severity == ERROR

    def __str__(self) -> str:
        where = str(self.origin) if self.origin else "?"
        if self.column:
            where = f"{where} [{self.column}]"
        return f"{self.severity}: {where}: {self.message}"


@dataclass(frozen=True, slots=True)
class ParseResult:
    methodology: str  # SC / SN
    type_file: str  # AN / SI / MA / MO / EQ
    items: tuple[ItemRecord, ...] = ()
    monetary_values: tuple[MonetaryValueRecord, ...] = ()
    compositions: tuple[CompositionRecord, ...] = ()
    issues: tuple[ParseIssue, ...] = ()
    # Analítico: uma composição com problema é pulada (e vira aviso) em vez
    # de recusar o arquivo. Vale na leitura e na conferência com a data-base.
    skip_bad_compositions: bool = False
    skipped: tuple[str, ...] = ()  # composições puladas pelo parser (código, ou "?" sem código)

    @property
    def ok(self) -> bool:
        return not any(issue.is_error for issue in self.issues)

    @property
    def errors(self) -> tuple[ParseIssue, ...]:
        return tuple(issue for issue in self.issues if issue.is_error)

    @property
    def warnings(self) -> tuple[ParseIssue, ...]:
        return tuple(issue for issue in self.issues if not issue.is_error)


@dataclass(slots=True)
class ResultBuilder:
    """
    Acumulador mutável para o parser montar o resultado linha a linha.
    `build()` devolve o `ParseResult` imutável.
    """

    methodology: str
    type_file: str
    items: list[ItemRecord] = field(default_factory=list)
    monetary_values: list[MonetaryValueRecord] = field(default_factory=list)
    compositions: list[CompositionRecord] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)
    skip_bad_compositions: bool = False
    skipped: list[str] = field(default_factory=list)

    def error(self, message: str, *, origin: SourceRef | None = None, column: str | None = None) -> None:
        self.issues.append(ParseIssue.error(message, origin=origin, column=column))

    def warning(self, message: str, *, origin: SourceRef | None = None, column: str | None = None) -> None:
        self.issues.append(ParseIssue.warning(message, origin=origin, column=column))

    def attribute(self, since: int, code: str) -> None:
        """Atribui ao item `code` os problemas registrados a partir de `since` que ainda não têm item."""
        for position in range(since, len(self.issues)):
            if self.issues[position].subject is None:
                self.issues[position] = replace(self.issues[position], subject=code)

    def build(self) -> ParseResult:
        return ParseResult(
            methodology=self.methodology,
            type_file=self.type_file,
            items=tuple(self.items),
            monetary_values=tuple(self.monetary_values),
            compositions=tuple(self.compositions),
            issues=tuple(self.issues),
            skip_bad_compositions=self.skip_bad_compositions,
            skipped=tuple(self.skipped),
        )
