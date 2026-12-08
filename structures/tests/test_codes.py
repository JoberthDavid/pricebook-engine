from decimal import Decimal

import pytest

from structures.codes import CodeKind, InvalidCode, composition_group, is_code, kind_of, normalize_code


@pytest.mark.parametrize(
    "cell, expected",
    [
        ("0307731", "0307731"),
        ("  E9571 ", "E9571"),
        ("P9824\xa0", "P9824"),  # espaço não separável, como em "Gasolina\xa0comum"
        (4900001, "4900001"),
        (4900001.0, "4900001"),
        (Decimal("4900001"), "4900001"),
        (None, None),
        ("", None),
        ("   ", None),
    ],
)
def test_normalize(cell, expected):
    assert normalize_code(cell) == expected


def test_text_keeps_leading_zeros_and_numbers_are_not_padded_by_default():
    assert normalize_code("0307731") == "0307731"
    assert normalize_code(307731) == "307731"
    assert normalize_code(307731, digits=7) == "0307731"
    assert normalize_code("307731", digits=7) == "0307731"
    # Só códigos numéricos são preenchidos
    assert normalize_code("M0003", digits=7) == "M0003"
    # E nunca truncados
    assert normalize_code("12345678", digits=7) == "12345678"


@pytest.mark.parametrize("cell", [True, 1.5, Decimal("2.5"), float("nan"), object()])
def test_invalid(cell):
    with pytest.raises(InvalidCode):
        normalize_code(cell)


@pytest.mark.parametrize(
    "code, kind",
    [
        ("0307731", CodeKind.COMPOSITION),
        ("5914655", CodeKind.COMPOSITION),
        ("E9001", CodeKind.EQUIPMENT),
        ("A9335", CodeKind.EQUIPMENT),
        ("P9801", CodeKind.WORKMAN),
        ("M0003", CodeKind.MATERIAL),
        ("307731", None),
        ("03077310", None),
        ("e9001", None),
        ("M003", None),
        ("", None),
        (None, None),
    ],
)
def test_kind_of(code, kind):
    assert kind_of(code) is kind
    assert is_code(code) is (kind is not None)


def test_is_code_with_kind():
    assert is_code("M0003", CodeKind.MATERIAL)
    assert not is_code("M0003", CodeKind.EQUIPMENT)


def test_composition_group():
    assert composition_group("0307731") == "03"
    assert composition_group("5914655") == "59"
