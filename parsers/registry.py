"""
Registro de parsers por (metodologia, tipo de arquivo).

Os apps `parsers_<metodologia>` registram os seus parsers no `ready()`.
Tirar um desses apps do `INSTALLED_APPS` tira os parsers dele: um upload
daquele tipo passa a falhar com `UnsupportedFileType`.
"""

from __future__ import annotations

from collections.abc import Callable

from parsers.base import Identification, Parser

_registry: dict[tuple[str, str], Parser] = {}

# Funções que reconhecem um arquivo pelo conteúdo, uma por metodologia.
# Recebem os bytes e o nome do leitor; devolvem None se o arquivo não é
# da metodologia delas.
Identifier = Callable[[bytes, str], "Identification | None"]
_identifiers: list[Identifier] = []


class DuplicateParser(ValueError):
    pass


class UnsupportedFileType(LookupError):
    def __init__(self, methodology: str, type_file: str):
        self.methodology = methodology
        self.type_file = type_file
        supported = ", ".join(f"{m}/{t}" for m, t in available()) or "nenhum"
        super().__init__(
            f"não há parser para metodologia {methodology} e tipo de arquivo {type_file} "
            f"(disponíveis: {supported})"
        )


def register(parser: Parser) -> None:
    if not isinstance(parser, Parser):
        raise TypeError(f"{parser!r} não implementa o contrato Parser")
    key = (str(parser.methodology), str(parser.type_file))
    if key in _registry:
        raise DuplicateParser(f"já existe um parser para {key[0]}/{key[1]}: {_registry[key]!r}")
    _registry[key] = parser


def unregister(methodology: str, type_file: str) -> None:
    _registry.pop((str(methodology), str(type_file)), None)


def get(methodology: str, type_file: str) -> Parser:
    try:
        return _registry[(str(methodology), str(type_file))]
    except KeyError:
        raise UnsupportedFileType(str(methodology), str(type_file)) from None


def available() -> list[tuple[str, str]]:
    return sorted(_registry)


def register_identifier(identifier: Identifier) -> None:
    if identifier not in _identifiers:
        _identifiers.append(identifier)


def identify(content: bytes, reader: str = "calamine") -> Identification | None:
    """A identificação da primeira metodologia que reconhecer o arquivo."""
    for identifier in _identifiers:
        found = identifier(content, reader)
        if found is not None:
            return found
    return None

