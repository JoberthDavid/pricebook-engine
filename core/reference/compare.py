"""
Gravação, leitura e comparação de instantâneos. Python puro.

Um instantâneo é um dicionário cujas seções são listas de registros
(dicionários com valores JSON). A ordem dos registros não importa: a
comparação trata cada seção como um multiconjunto, para que uma mudança
na ordem de gravação não apareça como diferença.
"""

from __future__ import annotations

import gzip
import io
import json
from collections import Counter
from pathlib import Path

FORMAT_VERSION = 1


def canonical(record: object) -> str:
    """Representação textual estável de um registro (chaves ordenadas)."""
    return json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sort_records(records: list) -> list:
    return sorted(records, key=canonical)


def dumps(snapshot: dict) -> bytes:
    """
    Serializa com as seções ordenadas e um registro por linha, para que
    o arquivo descompactado seja legível e dê diffs pequenos.
    """
    lines = ["{"]
    keys = sorted(snapshot)
    for position, key in enumerate(keys):
        value = snapshot[key]
        comma = "," if position < len(keys) - 1 else ""
        if isinstance(value, list):
            records = sort_records(value)
            lines.append(f"{json.dumps(key)}: [")
            for i, record in enumerate(records):
                tail = "," if i < len(records) - 1 else ""
                lines.append(f"  {canonical(record)}{tail}")
            lines.append(f"]{comma}")
        else:
            lines.append(f"{json.dumps(key)}: {canonical(value)}{comma}")
    lines.append("}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def write(snapshot: dict, path: Path) -> None:
    """Grava compactado. `mtime=0` faz o mesmo conteúdo gerar os mesmos bytes."""
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0) as gz:
        gz.write(dumps(snapshot))
    path.write_bytes(buffer.getvalue())


def read(path: Path) -> dict:
    with gzip.open(path, "rb") as gz:
        return json.loads(gz.read().decode("utf-8"))


def diff(expected: dict, actual: dict, *, examples: int = 10) -> list[str]:
    """
    Lista as diferenças entre dois instantâneos. Lista vazia: iguais.

    Para cada seção, informa quantos registros faltam (estão na
    referência e não no resultado) e quantos sobram, com alguns exemplos.
    """
    report: list[str] = []
    for section in sorted(set(expected) | set(actual)):
        if section not in actual:
            report.append(f"[{section}] seção ausente no resultado")
            continue
        if section not in expected:
            report.append(f"[{section}] seção nova, que não existe na referência")
            continue

        old, new = expected[section], actual[section]
        if not (isinstance(old, list) and isinstance(new, list)):
            if old != new:
                report.append(f"[{section}] esperado {old!r}, obtido {new!r}")
            continue

        old_counter = Counter(canonical(r) for r in old)
        new_counter = Counter(canonical(r) for r in new)
        missing = sorted((old_counter - new_counter).elements())
        extra = sorted((new_counter - old_counter).elements())
        if not missing and not extra:
            continue

        report.append(
            f"[{section}] referência: {len(old)} registros, resultado: {len(new)}; "
            f"{len(missing)} faltando, {len(extra)} sobrando"
        )
        for label, records in (("-", missing), ("+", extra)):
            for record in records[:examples]:
                report.append(f"  {label} {record}")
            if len(records) > examples:
                report.append(f"  {label} ... mais {len(records) - examples}")
    return report
