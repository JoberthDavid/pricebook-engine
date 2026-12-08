from decimal import Decimal

import pytest

from structures.money import InvalidValue, to_decimal
from structures.records import SourceRef

ORIGIN = SourceRef("Sheet1", 12)


def convert(cell, **kwargs):
    return to_decimal(cell, field="preço", origin=ORIGIN, **kwargs)


@pytest.mark.parametrize(
    "cell, expected",
    [
        (Decimal("12.345"), Decimal("12.345")),
        (7, Decimal("7")),
        (0, Decimal("0")),
        (-3, Decimal("-3")),
        # float: o valor que o Excel mostra, sem o erro binário
        (0.1, Decimal("0.1")),
        (7.0606, Decimal("7.0606")),
        (147.4518, Decimal("147.4518")),
        (2.0, Decimal("2.0")),
        (7e-05, Decimal("0.00007")),
        (1.732685, Decimal("1.732685")),
    ],
)
def test_numbers(cell, expected):
    result = convert(cell)
    assert result == expected
    assert isinstance(result, Decimal)


def test_float_does_not_expose_binary_error():
    assert str(convert(0.1)) == "0.1"
    assert convert(0.1) != Decimal(0.1)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("1.234,56", Decimal("1234.56")),
        ("1234,56", Decimal("1234.56")),
        ("-0,5", Decimal("-0.5")),
        ("12.345.678,9", Decimal("12345678.9")),
        ("1234.56", Decimal("1234.56")),
        ("-0.5", Decimal("-0.5")),
        ("12", Decimal("12")),
        ("  42,0  ", Decimal("42.0")),
        ("1.234", Decimal("1.234")),  # sem vírgula, um ponto é decimal
        ("1.234.567", Decimal("1234567")),  # mais de um ponto só pode ser milhar
    ],
)
def test_text_formats(text, expected):
    assert convert(text) == expected


@pytest.mark.parametrize(
    "text",
    ["1,234.56", "12,34,5", "1.23,4", "R$ 10", "abc", "1e5", "1 234", ",5", "5,", "--1", "1.2.3"],
)
def test_unrecognized_text_is_an_error(text):
    with pytest.raises(InvalidValue) as raised:
        convert(text)
    issue = raised.value.issue
    assert issue.is_error
    assert issue.origin == ORIGIN
    assert issue.column == "preço"
    assert "formato numérico não reconhecido" in issue.message
    assert repr(text) in issue.message


@pytest.mark.parametrize("cell", [None, "", "   "])
def test_empty(cell):
    with pytest.raises(InvalidValue, match="valor vazio"):
        convert(cell)
    assert convert(cell, allow_empty=True) is None


def test_dash():
    with pytest.raises(InvalidValue):
        convert("-")
    assert convert(" - ", dash_as_zero=True) == Decimal(0)


@pytest.mark.parametrize("cell", [True, False, float("nan"), float("inf"), Decimal("NaN"), object()])
def test_invalid_cells(cell):
    with pytest.raises(InvalidValue):
        convert(cell)
