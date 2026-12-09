"""
Registro de parsers por (metodologia, tipo de arquivo, formato).

O formato é `xlsx` ou `pdf` (parsers.formats). Um parser declara o seu em
`file_format`; sem o atributo, vale `xlsx`.

Os apps `parsers_<metodologia>` registram os seus parsers no `ready()`.
Tirar um desses apps do `INSTALLED_APPS` tira os parsers dele: um upload
daquele tipo passa a falhar com `UnsupportedFileType`.
"""

from __future__ import annotations

from collections.abc import Callable

from parsers.base import Identification, Parser
from parsers.formats import XLSX

_registry: dict[tuple[str, str, str], Parser] = {}

# Funções que reconhecem um arquivo pelo conteúdo, uma por metodologia.
# Recebem os bytes; devolvem None se o arquivo não é da metodologia delas.
Identifier = Callable[[bytes], "Identification | None"]
_identifiers: list[Identifier] = []


class DuplicateParser(ValueError):
    pass


class UnsupportedFileType(LookupError):
    def __init__(self, methodology: str, type_file: str, file_format: str = XLSX):
        self.methodology = methodology
        self.type_file = type_file
        self.file_format = file_format
        supported = ", ".join(f"{m}/{t} ({f})" for m, t, f in available()) or "nenhum"
        super().__init__(
            f"não há parser para metodologia {methodology}, tipo de arquivo {type_file} e formato "
            f"{file_format} (disponíveis: {supported})"
        )


def _format_of(parser: Parser) -> str:
    return str(getattr(parser, "file_format", XLSX))


def register(parser: Parser) -> None:
    if not isinstance(parser, Parser):
        raise TypeError(f"{parser!r} não implementa o contrato Parser")
    key = (str(parser.methodology), str(parser.type_file), _format_of(parser))
    if key in _registry:
        raise DuplicateParser(f"já existe um parser para {key[0]}/{key[1]} ({key[2]}): {_registry[key]!r}")
    _registry[key] = parser


def unregister(methodology: str, type_file: str, file_format: str = XLSX) -> None:
    _registry.pop((str(methodology), str(type_file), str(file_format)), None)


def get(methodology: str, type_file: str, file_format: str = XLSX) -> Parser:
    try:
        return _registry[(str(methodology), str(type_file), str(file_format))]
    except KeyError:
        raise UnsupportedFileType(str(methodology), str(type_file), str(file_format)) from None


def available() -> list[tuple[str, str, str]]:
    """(metodologia, tipo, formato) de cada parser registrado, em ordem."""
    return sorted(_registry)


def register_identifier(identifier: Identifier) -> None:
    if identifier not in _identifiers:
        _identifiers.append(identifier)


def identify(content: bytes) -> Identification | None:
    """A identificação da primeira metodologia que reconhecer o arquivo."""
    for identifier in _identifiers:
        found = identifier(content)
        if found is not None:
            return found
    return None

