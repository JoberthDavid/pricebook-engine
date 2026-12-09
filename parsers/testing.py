"""
Geradores mínimos de .xlsx e .pdf para os testes, só com a biblioteca padrão.

O projeto não depende de nenhuma biblioteca que escreva planilhas (o
openpyxl saiu na fase 7). Os testes precisam montar planilhas pequenas
com casos de borda; este módulo escreve o mínimo do formato Office Open
XML que o calamine lê: texto inline, números, booleanos e datas (com
formato de data, para virarem `date`/`datetime` na leitura).

    content = xlsx([["Código", "Valor"], ["M0003", 7.688]])
    content = xlsx({"Relatório": rows, "Outra": other_rows})

Cada item de `rows` é uma linha, a partir da linha 1; `None` é célula
vazia e `[]` é linha vazia. Só para testes.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterable, Mapping
from datetime import date, datetime, time
from decimal import Decimal
from xml.sax.saxutils import escape

_EPOCH = datetime(1899, 12, 30)
_DATE_STYLE = 1  # numFmtId 14 (data)
_DATETIME_STYLE = 2  # numFmtId 22 (data e hora)

_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
{sheets}
</Types>"""

_ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

_WORKBOOK = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets>{sheets}</sheets>
</workbook>"""

_WORKBOOK_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
{sheets}
<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="1"><fill><patternFill patternType="none"/></fill></fills>
<borders count="1"><border/></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="3">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="14" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="22" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
</cellXfs>
</styleSheet>"""


def _column(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _cell(reference: str, value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return f'<c r="{reference}" t="b"><v>{int(value)}</v></c>'
    if isinstance(value, datetime):
        serial = (value - _EPOCH).total_seconds() / 86400
        style = _DATE_STYLE if value.time() == time(0) else _DATETIME_STYLE
        return f'<c r="{reference}" s="{style}"><v>{serial!r}</v></c>'
    if isinstance(value, date):
        return _cell(reference, datetime(value.year, value.month, value.day))
    if isinstance(value, (int, float, Decimal)):
        return f'<c r="{reference}"><v>{value}</v></c>'
    text = escape(str(value))
    return f'<c r="{reference}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def _sheet(rows: Iterable[Iterable[object]]) -> str:
    body = []
    for number, row in enumerate(rows, start=1):
        cells = "".join(_cell(f"{_column(i)}{number}", value) for i, value in enumerate(row))
        if cells:
            body.append(f'<row r="{number}">{cells}</row>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(body)}</sheetData></worksheet>"
    )


def xlsx(rows: Iterable[Iterable[object]] | Mapping[str, Iterable[Iterable[object]]], sheet: str = "Sheet1") -> bytes:
    """Bytes de um .xlsx com uma planilha (`rows`) ou várias (`{nome: rows}`)."""
    sheets = dict(rows) if isinstance(rows, Mapping) else {sheet: rows}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        overrides, entries, relations = [], [], []
        for position, (name, sheet_rows) in enumerate(sheets.items(), start=1):
            overrides.append(
                f'<Override PartName="/xl/worksheets/sheet{position}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            entries.append(f'<sheet name="{escape(name)}" sheetId="{position}" r:id="rId{position}"/>')
            relations.append(
                f'<Relationship Id="rId{position}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{position}.xml"/>'
            )
            archive.writestr(f"xl/worksheets/sheet{position}.xml", _sheet(sheet_rows))
        archive.writestr("[Content_Types].xml", _CONTENT_TYPES.format(sheets="".join(overrides)))
        archive.writestr("_rels/.rels", _ROOT_RELS)
        archive.writestr("xl/workbook.xml", _WORKBOOK.format(sheets="".join(entries)))
        archive.writestr("xl/_rels/workbook.xml.rels", _WORKBOOK_RELS.format(sheets="".join(relations)))
        archive.writestr("xl/styles.xml", _STYLES)
    return buffer.getvalue()


# ----------------------------------------------------------------------
# PDF
# ----------------------------------------------------------------------


def _pdf_text(value: str) -> str:
    # Latin-1 (WinAnsi) cobre os acentos do português; parênteses e barra escapados.
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf(pages: Iterable[Iterable[tuple[float, float, str]]], *, font_size: float = 6) -> bytes:
    """
    Bytes de um PDF com texto em posições dadas, uma lista por página:
    `(x, top, texto)`, com `top` medido do alto da página (como o
    pdfplumber informa). Fonte Helvetica, página A4. Só para testes.
    """
    height = 841.92
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    pages = [list(items) for items in pages]
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    # Cada página ocupa dois objetos (conteúdo e página); o objeto Pages vem depois deles.
    pages_id = font + 2 * len(pages) + 1
    page_ids = []
    for items in pages:
        stream = "".join(
            f"BT /F1 {font_size} Tf {x:.2f} {height - top - font_size:.2f} Td ({_pdf_text(text)}) Tj ET\n"
            for x, top, text in items
        ).encode("latin-1")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(
            add(
                b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 595.32 841.92] "
                b"/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>" % (pages_id, font, content)
            )
        )
    kids = " ".join(f"{i} 0 R" for i in page_ids).encode()
    assert add(b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % len(page_ids)) == pages_id
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, catalog, xref))
    return out.getvalue()
