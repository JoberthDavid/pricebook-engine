"""
Leitura dos casos de referência. Python puro: não importa Django.

Estrutura de um caso:

    ingestion/tests/reference_cases/<nome>/
    ├── manifest.json        # planilhas e ordem de processamento
    ├── expected.json.gz     # instantâneo gravado com o código atual
    └── *.xlsx               # planilhas (opcional, ver abaixo)

As planilhas podem ficar fora do repositório. Nesse caso elas são
procuradas em `$PRICEBOOK_REFERENCE_FILES/<nome>/`.

Formato do manifest.json:

    {
      "description": "SICRO GO 01/2023 onerado",
      "files": [
        {"file": "SI.xlsx", "methodology": "SC", "uf": "GO",
         "type_system": "ON", "type_file": "SI", "data_base": "2023-01-01"},
        ...
      ]
    }

A ordem de `files` é a ordem de processamento. Os sintéticos (SI, MA,
MO, EQ) precisam vir antes do analítico (AN), que consulta os itens já
gravados para a mesma data-base.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

CASES_DIR = Path(__file__).resolve().parent.parent / "tests" / "reference_cases"
MANIFEST = "manifest.json"
EXPECTED = "expected.json.gz"
FILES_ENV = "PRICEBOOK_REFERENCE_FILES"

_TYPE_FILES = {"AN", "SI", "MA", "MO", "EQ"}
_TYPE_SYSTEMS = {"ON", "DS", "NA"}
_METHODOLOGIES = {"SC", "SN"}
_REQUIRED = ("file", "methodology", "uf", "type_system", "type_file", "data_base")


class InvalidManifest(ValueError):
    pass


@dataclass(frozen=True)
class ReferenceFile:
    file: str
    methodology: str
    uf: str
    type_system: str
    type_file: str
    data_base: date


@dataclass(frozen=True)
class ReferenceCase:
    name: str
    path: Path
    description: str
    files: tuple[ReferenceFile, ...]

    @property
    def expected_path(self) -> Path:
        return self.path / EXPECTED

    def search_dirs(self) -> list[Path]:
        dirs = [self.path]
        external = os.environ.get(FILES_ENV)
        if external:
            dirs.append(Path(external) / self.name)
        return dirs

    def locate(self, reference_file: ReferenceFile) -> Path | None:
        for directory in self.search_dirs():
            candidate = directory / reference_file.file
            if candidate.is_file():
                return candidate
        return None

    def missing_files(self) -> list[str]:
        return [f.file for f in self.files if self.locate(f) is None]


def _parse_file(entry: object, index: int, manifest: Path) -> ReferenceFile:
    where = f"{manifest}: files[{index}]"
    if not isinstance(entry, dict):
        raise InvalidManifest(f"{where} precisa ser um objeto")
    missing = [key for key in _REQUIRED if key not in entry]
    if missing:
        raise InvalidManifest(f"{where} sem os campos {', '.join(missing)}")

    if entry["methodology"] not in _METHODOLOGIES:
        raise InvalidManifest(f"{where}: methodology inválida: {entry['methodology']!r}")
    if entry["type_file"] not in _TYPE_FILES:
        raise InvalidManifest(f"{where}: type_file inválido: {entry['type_file']!r}")
    if entry["type_system"] not in _TYPE_SYSTEMS:
        raise InvalidManifest(f"{where}: type_system inválido: {entry['type_system']!r}")
    try:
        data_base = date.fromisoformat(entry["data_base"])
    except (TypeError, ValueError):
        raise InvalidManifest(
            f"{where}: data_base precisa estar no formato AAAA-MM-DD"
        ) from None

    file_name = entry["file"]
    if not isinstance(file_name, str) or Path(file_name).name != file_name:
        raise InvalidManifest(f"{where}: file precisa ser só o nome do arquivo")

    return ReferenceFile(
        file=file_name,
        methodology=entry["methodology"],
        uf=entry["uf"],
        type_system=entry["type_system"],
        type_file=entry["type_file"],
        data_base=data_base,
    )


def load_case(path: Path) -> ReferenceCase:
    manifest = path / MANIFEST
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise InvalidManifest(f"{manifest}: JSON inválido ({error})") from None

    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, list) or not files:
        raise InvalidManifest(f"{manifest}: 'files' precisa ser uma lista não vazia")

    parsed = tuple(_parse_file(entry, i, manifest) for i, entry in enumerate(files))

    names = [f.file for f in parsed]
    repeated = sorted({n for n in names if names.count(n) > 1})
    if repeated:
        raise InvalidManifest(f"{manifest}: arquivos repetidos: {', '.join(repeated)}")

    return ReferenceCase(
        name=path.name,
        path=path,
        description=str(data.get("description", "")),
        files=parsed,
    )


def discover_cases(root: Path = CASES_DIR) -> list[ReferenceCase]:
    if not root.is_dir():
        return []
    return [load_case(manifest.parent) for manifest in sorted(root.glob(f"*/{MANIFEST}"))]
