"""
Leitor de planilha: python-calamine (decisão D3).

Fixado na 0.8.3, a última versão que aceita Python 3.10 (a partir da
0.9.0 o mínimo é 3.11). Medido nas planilhas de DF 07/2023: o analítico
(214.904 linhas) é lido em 1,6 s, contra 22 s do openpyxl, com valores
idênticos aos dele (comparação feita antes da remoção do openpyxl, na
fase 7).

`to_python(skip_empty_area=False)` começa na célula A1, então a posição
da linha na lista é o número da linha no Excel menos 1.
"""

from __future__ import annotations

import io
from collections.abc import Iterator

from parsers.base import ReadError, SheetNotFound
from parsers.readers import Row, normalized_rows


def _open(content: bytes):
    try:
        from python_calamine import CalamineWorkbook
    except ImportError:  # pragma: no cover - depende do ambiente
        raise ReadError("python-calamine não está instalado (veja requirements.txt)") from None
    try:
        return CalamineWorkbook.from_filelike(io.BytesIO(content))
    except Exception as error:
        raise ReadError(f"não foi possível abrir a planilha com o calamine: {error}") from error


class CalamineReader:
    name = "calamine"

    def sheet_names(self, content: bytes) -> list[str]:
        workbook = _open(content)
        try:
            return list(workbook.sheet_names)
        finally:
            workbook.close()

    def iter_rows(self, content: bytes, sheet: str | None = None) -> Iterator[Row]:
        workbook = _open(content)
        try:
            names = list(workbook.sheet_names)
            if not names:
                raise ReadError("o arquivo não tem planilhas")
            name = names[0] if sheet is None else sheet
            if name not in names:
                raise SheetNotFound(name, names)
            try:
                data = workbook.get_sheet_by_name(name).to_python(skip_empty_area=False)
            except Exception as error:
                raise ReadError(f"não foi possível ler a planilha {name!r}: {error}") from error
        finally:
            workbook.close()
        return normalized_rows(data)
