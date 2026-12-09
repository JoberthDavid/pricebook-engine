"""
Contrato dos leitores, com uma planilha gerada no próprio teste.

Os testes rodam com cada leitor instalado. Sem o python-calamine, os
casos dele são ignorados (o CI instala os dois).
"""

import importlib.util
import io
from datetime import date, datetime, time

import openpyxl
import pytest

from parsers.base import ReadError, SheetNotFound
from parsers.readers import DEFAULT_READER, READERS, Row, get_reader, normalize_cell, normalized_rows


def _available(name):
    module = {"calamine": "python_calamine", "openpyxl": "openpyxl"}[name]
    return importlib.util.find_spec(module) is not None


READER_PARAMS = [
    pytest.param(name, marks=pytest.mark.skipif(not _available(name), reason=f"{name} não instalado"))
    for name in READERS
]


def _workbook() -> bytes:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Relatório"
    sheet["B2"] = "SICRO"  # dados começam fora de A1
    sheet["A4"] = "0307731"  # código com zero à esquerda
    sheet["B4"] = " Concreto  "  # texto sem strip
    sheet["C4"] = 1.0  # inteiro gravado como float
    sheet["D4"] = 7.0606
    sheet["E4"] = 12
    sheet["A6"] = "M0003"  # linha 5 vazia no meio
    sheet["B6"] = True
    sheet["C6"] = datetime(2023, 7, 1)
    sheet["D6"] = datetime(2023, 7, 1, 13, 30)
    sheet["A9"] = None  # linhas vazias no fim não aparecem
    other = workbook.create_sheet("Outra")
    other["A1"] = "outra planilha"
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


CONTENT = _workbook()

EXPECTED = [
    Row(1, ()),
    Row(2, (None, "SICRO")),
    Row(3, ()),
    Row(4, ("0307731", " Concreto  ", 1, 7.0606, 12)),
    Row(5, ()),
    Row(6, ("M0003", True, date(2023, 7, 1), datetime(2023, 7, 1, 13, 30))),
]


@pytest.mark.parametrize("name", READER_PARAMS)
def test_rows_are_normalized_and_numbered(name):
    reader = get_reader(name)
    assert reader.name == name
    assert list(reader.iter_rows(CONTENT)) == EXPECTED


@pytest.mark.parametrize("name", READER_PARAMS)
def test_sheet_names_and_selection(name):
    reader = get_reader(name)
    assert reader.sheet_names(CONTENT) == ["Relatório", "Outra"]
    assert list(reader.iter_rows(CONTENT, "Outra")) == [Row(1, ("outra planilha",))]


@pytest.mark.parametrize("name", READER_PARAMS)
def test_missing_sheet(name):
    with pytest.raises(SheetNotFound) as raised:
        list(get_reader(name).iter_rows(CONTENT, "Nenhuma"))
    assert raised.value.available == ["Relatório", "Outra"]


@pytest.mark.parametrize("name", READER_PARAMS)
def test_invalid_file_is_read_error(name):
    with pytest.raises(ReadError):
        list(get_reader(name).iter_rows(b"isto nao e um xlsx"))


def test_default_and_unknown_reader():
    assert DEFAULT_READER == "calamine"
    with pytest.raises(ValueError, match="leitor desconhecido"):
        get_reader("pandas")


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, None),
        ("", None),
        (" ", " "),
        (1.0, 1),
        (-3.0, -3),
        (2.5, 2.5),
        (7, 7),
        (True, True),
        (False, False),
        (datetime(2023, 7, 1), date(2023, 7, 1)),
        (datetime(2023, 7, 1, 0, 0, 1), datetime(2023, 7, 1, 0, 0, 1)),
        (time(13, 30), time(13, 30)),
    ],
)
def test_normalize_cell(value, expected):
    result = normalize_cell(value)
    assert result == expected
    assert type(result) is type(expected)


def test_normalized_rows_trims_and_keeps_inner_empty_rows():
    raw = [
        ["", None],
        ["a", "", None],
        [None],
        ["b", 2.0],
        ["", ""],
        [None, None],
    ]
    assert list(normalized_rows(raw)) == [
        Row(1, ()),
        Row(2, ("a",)),
        Row(3, ()),
        Row(4, ("b", 2)),
    ]
