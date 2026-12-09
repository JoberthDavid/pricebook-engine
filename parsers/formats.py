"""
Formato do arquivo, pelos primeiros bytes (não pela extensão do nome).

Um mesmo relatório pode chegar em xlsx ou em PDF (o DNIT publicou alguns
anos do SICRO só em PDF). O registro de parsers guarda um parser por
metodologia, tipo e formato.
"""

from __future__ import annotations

XLSX = "xlsx"
PDF = "pdf"
FORMATS = (XLSX, PDF)


def detect(content: bytes) -> str | None:
    """`xlsx` (um zip), `pdf`, ou `None` se não for nenhum dos dois."""
    head = content[:8]
    if head.startswith(b"%PDF"):
        return PDF
    if head.startswith(b"PK\x03\x04"):
        return XLSX
    return None
