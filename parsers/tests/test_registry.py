from datetime import date

import pytest

from parsers import registry
from parsers.base import ParseContext, Parser
from structures.choices import FileType, Methodology
from structures.result import ParseResult


class FakeParser:
    def __init__(self, methodology="SC", type_file="SI"):
        self.methodology = methodology
        self.type_file = type_file

    def parse(self, content: bytes, context: ParseContext) -> ParseResult:
        return ParseResult(self.methodology, self.type_file)

    def __repr__(self):
        return f"FakeParser({self.methodology}/{self.type_file})"


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch):
    monkeypatch.setattr(registry, "_registry", {})
    monkeypatch.setattr(registry, "_identifiers", [])


def test_register_and_get():
    parser = FakeParser("SC", "SI")
    registry.register(parser)

    assert registry.get("SC", "SI") is parser
    assert isinstance(parser, Parser)


def test_enum_members_and_text_are_the_same_key():
    parser = FakeParser(Methodology.SICRO, FileType.SINTETICO)
    registry.register(parser)

    assert registry.get("SC", "SI") is parser
    assert registry.get(Methodology.SICRO, FileType.SINTETICO) is parser
    assert registry.available() == [("SC", "SI")]


def test_duplicate_is_refused():
    registry.register(FakeParser("SC", "AN"))
    with pytest.raises(registry.DuplicateParser, match="SC/AN"):
        registry.register(FakeParser("SC", "AN"))


def test_unsupported_lists_what_is_available():
    registry.register(FakeParser("SC", "SI"))
    registry.register(FakeParser("SC", "AN"))

    with pytest.raises(registry.UnsupportedFileType) as raised:
        registry.get("SN", "AN")

    assert raised.value.methodology == "SN"
    assert "disponíveis: SC/AN, SC/SI" in str(raised.value)


def test_unsupported_with_empty_registry():
    with pytest.raises(registry.UnsupportedFileType, match="disponíveis: nenhum"):
        registry.get("SC", "SI")


def test_available_is_sorted_and_unregister_removes():
    registry.register(FakeParser("SC", "SI"))
    registry.register(FakeParser("SC", "AN"))
    registry.register(FakeParser("SN", "SI"))

    assert registry.available() == [("SC", "AN"), ("SC", "SI"), ("SN", "SI")]

    registry.unregister("SC", "AN")
    registry.unregister("SC", "XX")  # inexistente: sem erro
    assert registry.available() == [("SC", "SI"), ("SN", "SI")]


def test_object_without_contract_is_refused():
    class NoParse:
        methodology = "SC"
        type_file = "SI"

    with pytest.raises(TypeError):
        registry.register(NoParse())


def test_parser_receives_context():
    parser = FakeParser()
    registry.register(parser)
    context = ParseContext("SC", "SI", "DF", "ON", date(2023, 7, 1))

    result = registry.get("SC", "SI").parse(b"", context)

    assert result.ok and result.type_file == "SI"
    assert context.sheet_name is None


def test_identify_uses_the_first_identifier_that_recognizes():
    from parsers.base import Identification

    seen = []

    def not_mine(content, reader):
        seen.append(("not_mine", reader))
        return None

    def mine(content, reader):
        seen.append(("mine", reader))
        return Identification("SC", type_file="SI")

    registry.register_identifier(not_mine)
    registry.register_identifier(mine)
    registry.register_identifier(mine)  # repetido: ignorado

    assert registry.identify(b"...", "openpyxl") == Identification("SC", type_file="SI")
    assert seen == [("not_mine", "openpyxl"), ("mine", "openpyxl")]


def test_identify_without_identifiers():
    assert registry.identify(b"...") is None

