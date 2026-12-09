"""
Contrato do leitor, com uma planilha gerada no próprio teste
(parsers.testing, sem biblioteca de escrita de planilhas).
"""

from datetime import date, datetime, time

import pytest

from parsers.base import ReadError, SheetNotFound
from parsers.readers import (
    DEFAULT_READER,
    READERS,
    Row,
    get_reader,
    normalize_cell,
    normalized_rows,
)
from parsers.testing import xlsx

pytest.importorskip("python_calamine")

READER_PARAMS = list(READERS)


def _workbook() -> bytes:
    return xlsx(
        {
            "Relatório": [
                [],
                [None, "SICRO"],  # dados começam fora de A1
                [],
                ["0307731", " Concreto  ", 1.0, 7.0606, 12],  # zero à esquerda, texto sem strip, 1.0 vira 1
                [],  # linha vazia no meio
                ["M0003", True, datetime(2023, 7, 1), datetime(2023, 7, 1, 13, 30)],
                [],
                [],
                [None],  # linhas vazias no fim não aparecem
            ],
            "Outra": [["outra planilha"]],
        }
    )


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
    assert DEFAULT_READER == "calamine" and READERS == ("calamine",)
    for name in ("openpyxl", "pandas"):
        with pytest.raises(ValueError, match="leitor desconhecido"):
            get_reader(name)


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
