"""
Leitor reserva: openpyxl em modo somente leitura (decisão D3).

Puro Python e já dependência do projeto. Bem mais lento que o calamine
no analítico (22 s contra 1,6 s em DF 07/2023), com os mesmos valores.
Fica disponível enquanto o caminho antigo existir; a fase 7 decide se
ele sai do requirements.txt.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterator

import openpyxl
from openpyxl.utils.exceptions import InvalidFileException

from parsers.base import ReadError, SheetNotFound
from parsers.readers import Row, normalized_rows


def _open(content: bytes):
    try:
        return openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError, ValueError) as error:
        raise ReadError(f"não foi possível abrir a planilha com o openpyxl: {error}") from error


class OpenpyxlReader:
    name = "openpyxl"

    def sheet_names(self, content: bytes) -> list[str]:
        workbook = _open(content)
        try:
            return list(workbook.sheetnames)
        finally:
            workbook.close()

    def iter_rows(self, content: bytes, sheet: str | None = None) -> Iterator[Row]:
        workbook = _open(content)
        names = list(workbook.sheetnames)
        if not names:
            workbook.close()
            raise ReadError("o arquivo não tem planilhas")
        name = names[0] if sheet is None else sheet
        if name not in names:
            workbook.close()
            raise SheetNotFound(name, names)
        return self._rows(workbook, name)

    @staticmethod
    def _rows(workbook, name: str) -> Iterator[Row]:
        try:
            yield from normalized_rows(workbook[name].iter_rows(values_only=True))
        finally:
            workbook.close()
