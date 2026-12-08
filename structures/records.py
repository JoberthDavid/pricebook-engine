"""
Registros tipados que o parser entrega à ingestão.

Imutáveis e sem lógica. Os nomes seguem os models atuais para facilitar
o mapeamento em `core/ingestion`:

| Registro              | Model                                       |
|-----------------------|---------------------------------------------|
| `ItemRecord`          | `GenericItem` + `GenericDescription`        |
| `MonetaryValueRecord` | `MonetaryValue`                             |
| `CompositionRecord`   | `Composition`                               |
| `InputRecord`         | `EquipmentItem`, `WorkmanItem`, `MaterialItem`, `AuxiliaryActivityItem`, `TransportItem` |

Regras de tipo (seção 2 de docs/arquitetura-parser.md): código sempre
texto, dinheiro e quantidades sempre `Decimal`, célula vazia `None`.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class SourceRef:
    """Origem de um registro na planilha, para mensagens de erro."""

    sheet: str
    row: int  # 1-based, como o Excel mostra

    def __str__(self) -> str:
        return f"{self.sheet}!{self.row}"


@dataclass(frozen=True, slots=True)
class ItemRecord:
    """Uma linha de sintético: código, descrição e unidade."""

    code: str  # "0919013", "E9571", "P9824"
    description: str
    unit: str
    origin: SourceRef


@dataclass(frozen=True, slots=True)
class MonetaryValueRecord:
    code: str
    unit: str
    value: Decimal
    group: str  # CO / MA / MO / EQ
    classification: str  # PC / CT / PR / IM
    origin: SourceRef


@dataclass(frozen=True, slots=True)
class InputRecord:
    """Um insumo de composição no analítico."""

    kind: str  # EQ / MO / MA / AX / TF / LN / RP / PV / FO
    code: str  # código do insumo (ou da composição auxiliar ou de transporte)
    quantity: Decimal
    unit: str
    use: Decimal | None = None  # só EQ (utilização produtiva)
    proprietary_code: str | None = None  # só transportes: o item transportado
    description: str | None = None  # como aparece na linha do analítico
    origin: SourceRef | None = None


@dataclass(frozen=True, slots=True)
class CompositionRecord:
    code: str
    description: str
    unit: str
    production: Decimal
    fic: Decimal
    group: str  # code[:2], como hoje
    inputs: tuple[InputRecord, ...]
    origin: SourceRef
