"""
Identificação de uma planilha do SICRO pelo conteúdo (fase 9b).

Usa só o cabeçalho: as primeiras linhas da primeira planilha (xlsx) ou da
primeira página (PDF):

- metodologia: o título "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO";
- tipo: o analítico tem "Custo Unitário de Referência"; os sintéticos são
  reconhecidos pelo detector de linha de dados de cada um (o mesmo do
  parser), aplicado às primeiras linhas;
- sistema: "Com desoneração" no cabeçalho é DS; sem a marcação, ou com
  "Sem desoneração", ON. Materiais são sempre NA;
- UF e data-base: o nome do estado e "Mês/AAAA" ("Distrito Federal -
  Julho/2023"), juntos ou em células separadas, como no analítico.

Relatórios do SICRO que o sistema não ingere (Origem de Preços, Encargos
Sociais) são reconhecidos e marcados como ignorados.

Comparações sem acento e sem diferença de maiúsculas.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from parsers import formats
from parsers.base import Identification
from parsers.readers import get_reader
from structures.choices import (
    ANALITICO,
    DESONERADO,
    MATERIAL,
    NAO_APLICAVEL,
    ONERADO,
    SICRO,
)

HEADER_ROWS = 12

UF_NAMES = {
    "Acre": "AC",
    "Alagoas": "AL",
    "Amapá": "AP",
    "Amazonas": "AM",
    "Bahia": "BA",
    "Ceará": "CE",
    "Distrito Federal": "DF",
    "Espírito Santo": "ES",
    "Goiás": "GO",
    "Maranhão": "MA",
    "Mato Grosso do Sul": "MS",
    "Mato Grosso": "MT",
    "Minas Gerais": "MG",
    "Pará": "PA",
    "Paraíba": "PB",
    "Paraná": "PR",
    "Pernambuco": "PE",
    "Piauí": "PI",
    "Rio de Janeiro": "RJ",
    "Rio Grande do Norte": "RN",
    "Rio Grande do Sul": "RS",
    "Rondônia": "RO",
    "Roraima": "RR",
    "Santa Catarina": "SC",
    "São Paulo": "SP",
    "Sergipe": "SE",
    "Tocantins": "TO",
}

MONTHS = [
    "janeiro",
    "fevereiro",
    "marco",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]

REPORT_NAMES = {
    "SI": "Sintético de Composições de Custos",
    "MA": "Sintético de Materiais",
    "MO": "Sintético de Mão de Obra",
    "EQ": "Sintético de Equipamentos",
    "AN": "Analítico de Composições de Custos",
}


def fold(text: str) -> str:
    """Sem acentos, minúsculas e espaços simples."""
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(without_accents.casefold().split())


SICRO_BANNER = fold("SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO")
ANALYTIC_MARKER = fold("Custo Unitário de Referência")
PRICE_ORIGIN_MARKER = fold("Planilha de Origem Metodológica de Preço")
SOCIAL_CHARGES_MARKER = fold("Encargos Sociais (%)")
WITH_RELIEF = fold("Com desoneração")

_DATA_BASE = re.compile(r"\b(" + "|".join(MONTHS) + r")\s*/\s*(\d{4})\b")
# Nomes mais longos primeiro ("Mato Grosso do Sul" antes de "Mato Grosso").
_UF = re.compile(
    r"\b(" + "|".join(re.escape(fold(n)) for n in sorted(UF_NAMES, key=len, reverse=True)) + r")\b"
)
_UF_BY_FOLDED = {fold(name): code for name, code in UF_NAMES.items()}


def _synthetic_parsers():
    from parsers_sicro.synthetic import (
        SicroCompositionsParser,
        SicroEquipmentParser,
        SicroMaterialsParser,
        SicroWorkmenParser,
    )

    return (SicroCompositionsParser(), SicroMaterialsParser(), SicroWorkmenParser(), SicroEquipmentParser())


def _xlsx_header(content: bytes):
    """Texto do cabeçalho, nome da primeira planilha e tipo pelo detector de linha."""
    sheet_reader = get_reader()
    sheets = sheet_reader.sheet_names(content)
    rows = []
    for row in sheet_reader.iter_rows(content, sheets[0] if sheets else None):
        if row.number > HEADER_ROWS:
            break
        rows.append(row)
    header = " | ".join(str(c) for row in rows for c in row.cells if isinstance(c, str) and c.strip())
    synthetic = next(
        (str(p.type_file) for p in _synthetic_parsers() if any(p.is_data_row(row.cells) for row in rows)),
        None,
    )
    return header, (sheets[0] if sheets else ""), synthetic


_PDF_CODES = (
    (re.compile(r"\d{7}"), "SI"),
    (re.compile(r"M\d{4}"), "MA"),
    (re.compile(r"P\d{4}"), "MO"),
    (re.compile(r"[EA]\d{4}"), "EQ"),
)


def _pdf_header(content: bytes):
    """O mesmo, para PDF: texto da primeira página e tipo pelo código da primeira linha de dados."""
    from parsers.readers import pdf

    lines = next(pdf.iter_pages(content, last=1), [])
    header = " | ".join(line.text for line in lines[:HEADER_ROWS])
    synthetic = None
    for line in lines:
        first = line.words[0]
        if first.x0 >= 50:
            continue
        synthetic = next((t for pattern, t in _PDF_CODES if pattern.fullmatch(first.text)), None)
        if synthetic:
            break
    return header, "", synthetic


def identify(content: bytes) -> Identification | None:
    file_format = formats.detect(content)
    if file_format == formats.PDF:
        raw_header, sheet, synthetic = _pdf_header(content)
    elif file_format == formats.XLSX:
        raw_header, sheet, synthetic = _xlsx_header(content)
    else:
        return None
    header = fold(raw_header)

    if PRICE_ORIGIN_MARKER in header:
        return Identification(SICRO, report="Origem de Preços", ignored="o sistema não ingere o relatório de Origem de Preços")
    if SICRO_BANNER not in header:
        return None
    if SOCIAL_CHARGES_MARKER in header or fold(sheet) == "encargos":
        return Identification(SICRO, report="Encargos Sociais", ignored="o sistema não ingere o relatório de Encargos Sociais")

    uf_match = _UF.search(header)
    date_match = _DATA_BASE.search(header)
    uf = _UF_BY_FOLDED[uf_match.group(1)] if uf_match else None
    data_base = date(int(date_match.group(2)), MONTHS.index(date_match.group(1)) + 1, 1) if date_match else None

    type_file = ANALITICO if ANALYTIC_MARKER in header else synthetic
    if type_file is None:
        return Identification(SICRO, uf=uf, data_base=data_base, report="relatório do SICRO não reconhecido")

    if type_file == MATERIAL:
        type_system = NAO_APLICAVEL
    else:
        type_system = DESONERADO if WITH_RELIEF in header else ONERADO

    report = REPORT_NAMES[type_file] + (" com desoneração" if type_system == DESONERADO else "")
    if file_format == formats.PDF:
        report += " (PDF)"
    return Identification(
        SICRO,
        type_file=type_file,
        type_system=type_system,
        uf=uf,
        data_base=data_base,
        report=report,
    )
