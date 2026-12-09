from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from structures.records import ItemRecord, MonetaryValueRecord, SourceRef
from structures.result import ParseIssue, ParseResult, ResultBuilder

ORIGIN = SourceRef("Sheet1", 4)


def test_issue_constructors_and_str():
    error = ParseIssue.error("valor vazio", origin=ORIGIN, column="preço")
    warning = ParseIssue.warning("linha não reconhecida")

    assert error.is_error and not warning.is_error
    assert str(error) == "error: Sheet1!4 [preço]: valor vazio"
    assert str(warning) == "warning: ?: linha não reconhecida"


def test_issue_rejects_unknown_severity():
    with pytest.raises(ValueError):
        ParseIssue("fatal", "x")


def test_result_ok_errors_and_warnings():
    warning = ParseIssue.warning("aviso")
    error = ParseIssue.error("erro")

    assert ParseResult("SC", "SI").ok
    assert ParseResult("SC", "SI", issues=(warning,)).ok

    result = ParseResult("SC", "SI", issues=(warning, error))
    assert not result.ok
    assert result.errors == (error,)
    assert result.warnings == (warning,)


def test_builder_produces_immutable_result():
    builder = ResultBuilder("SC", "MA")
    builder.items.append(ItemRecord("M0003", "Aço CA 25", "kg", ORIGIN))
    builder.monetary_values.append(
        MonetaryValueRecord("M0003", "kg", Decimal("7.688"), "MA", "PC", ORIGIN)
    )
    builder.warning("linha não reconhecida", origin=SourceRef("Sheet1", 1))

    result = builder.build()

    assert result.ok
    assert result.type_file == "MA"
    assert isinstance(result.items, tuple) and len(result.items) == 1
    assert result.monetary_values[0].value == Decimal("7.688")
    assert result.issues[0].origin == SourceRef("Sheet1", 1)

    builder.error("depois do build")
    assert result.ok, "o resultado já construído não muda"

    with pytest.raises(FrozenInstanceError):
        result.items[0].code = "M9999"


def test_attribute_sets_subject_only_on_new_issues_without_one():
    from structures.result import ResultBuilder

    builder = ResultBuilder("SC", "MA")
    builder.error("antes")
    since = len(builder.issues)
    builder.error("valor inválido")
    builder.issues.append(ParseIssue.error("já tem", subject="M0002"))
    builder.attribute(since, "M0001")

    assert [issue.subject for issue in builder.build().issues] == [None, "M0001", "M0002"]
