"""
As constantes e listas de opções foram movidas de core/usefuls/choices.py
para structures/choices.py. Os models e as migrations dependem delas,
então este teste fixa os valores. Se precisar mudar algum, isso é uma
mudança de modelagem (fora do escopo da refatoração).
"""

import pytest

from structures import choices
from structures.choices import (
    TRANSPORT_KINDS,
    Classification,
    FileType,
    InputKind,
    ItemGroup,
    Methodology,
    TypeSystem,
    Uf,
)

ENUM_TO_CHOICES = [
    (Methodology, choices.METHODOLOGY),
    (FileType, choices.FILE),
    (TypeSystem, choices.TYPE_SYSTEM),
    (ItemGroup, choices.GENERIC_GROUP),
    (InputKind, choices.INPUT_GROUP),
    (Classification, choices.MONETARY),
    (Uf, choices.UF),
]


@pytest.mark.parametrize("enum, options", ENUM_TO_CHOICES, ids=lambda x: getattr(x, "__name__", ""))
def test_enums_match_choices_in_order(enum, options):
    assert [member.value for member in enum] == [value for value, _ in options]


def test_enum_members_behave_like_stored_text():
    assert Methodology.SICRO == "SC"
    assert str(Methodology.SICRO) == "SC"
    assert f"{FileType.SINTETICO}" == "SI"
    assert {"MA": 1}[ItemGroup.MATERIAL] == 1


def test_values_shared_between_sets_stay_in_separate_enums():
    assert Methodology.SICRO == Uf.SANTA_CATARINA == "SC"
    assert Methodology.SICRO is not Uf.SANTA_CATARINA
    assert ItemGroup.MATERIAL == Uf.MARANHAO == "MA"


def test_transport_kinds():
    assert {str(kind) for kind in TRANSPORT_KINDS} == {"TF", "LN", "RP", "PV", "FO"}


def test_choice_values_and_labels_are_unchanged():
    assert choices.FILE == [
        ("AN", "ANALÍTICO"),
        ("SI", "SINTÉTICO"),
        ("EQ", "EQUIPAMENTO"),
        ("MO", "MÃO DE OBRA"),
        ("MA", "MATERIAL"),
    ]
    assert choices.METHODOLOGY == [("SC", "SICRO"), ("SN", "SINAPI")]
    assert choices.TYPE_SYSTEM == [("ON", "ONERADO"), ("DS", "DESONERADO"), ("NA", "NÃO APLICÁVEL")]
    assert choices.GENERIC_GROUP == [
        ("CO", "COMPOSIÇÃO"),
        ("EQ", "EQUIPAMENTO"),
        ("MO", "MÃO DE OBRA"),
        ("MA", "MATERIAL"),
    ]
    assert choices.MONETARY == [("CT", "CUSTO"), ("PC", "PREÇO"), ("PR", "PRODUTIVO"), ("IM", "IMPRODUTIVO")]
    assert [value for value, _ in choices.INPUT_GROUP] == ["EQ", "MO", "MA", "AX", "TF", "LN", "RP", "PV", "FO"]
    # O original rotulava o Acre como 'AMAZONAS'; corrigido na migration 0005.
    assert choices.UF[0] == ("AC", "ACRE")
    assert [label for _, label in choices.UF].count("AMAZONAS") == 1
    assert len(choices.UF) == 27
    assert len(choices.COMPOSITION_GROUP) == 44


def test_star_import_exports_constants_and_enums():
    namespace: dict = {}
    exec("from structures.choices import *", namespace)
    assert namespace["SICRO"] == "SC"
    assert namespace["UF"] is choices.UF
    assert namespace["InputKind"] is InputKind
    assert "Enum" not in namespace
