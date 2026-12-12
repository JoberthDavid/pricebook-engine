"""Leitura do CSV das estações da DNIT 182/2018-PRO.

Usado pela migração que cadastra as estações e pelo comando
import_ner_stations, que atualiza o cadastro a partir de outro CSV.
"""

from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

NORM_CSV = Path(__file__).resolve().parent / "data" / "ner_stations_dnit_182_2018.csv"
EXPECTED_STATIONS = 82
REQUIRED_FIELDS = {"code", "name", "municipality", "state", "latitude", "longitude", "operator", "nd", "nere"}


class StationFileError(ValueError):
    pass


def _decimal(value: str) -> Decimal | None:
    value = value.strip().replace(",", ".")
    return Decimal(value) if value else None


def _record(row: dict, line: int) -> dict:
    try:
        record = {
            "code": row["code"].strip(),
            "name": row["name"].strip(),
            "municipality": row["municipality"].strip(),
            "state": row["state"].strip().upper(),
            "operator": row["operator"].strip(),
            "latitude": _decimal(row["latitude"]),
            "longitude": _decimal(row["longitude"]),
            "nd": _decimal(row["nd"]),
            "nere": _decimal(row["nere"]),
        }
        if not record["code"]:
            raise ValueError("código vazio")
        if not record["name"]:
            raise ValueError("nome vazio")
        if len(record["state"]) != 2:
            raise ValueError("UF inválida")
        if record["nere"] is None or not Decimal("1") <= record["nere"] <= Decimal("12"):
            raise ValueError("NERE fora do intervalo normativo (1 a 12)")
        if record["latitude"] is None or not Decimal("-90") <= record["latitude"] <= Decimal("90"):
            raise ValueError("latitude inválida")
        if record["longitude"] is None or not Decimal("-180") <= record["longitude"] <= Decimal("180"):
            raise ValueError("longitude inválida")
    except (ValueError, InvalidOperation, KeyError, AttributeError) as exc:
        raise StationFileError(f"Linha {line} do CSV: {exc}.") from exc
    return record


def read_stations(path: Path | str = NORM_CSV, *, expected: int | None = EXPECTED_STATIONS) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = REQUIRED_FIELDS - set(reader.fieldnames or ())
        if missing:
            raise StationFileError(f"Colunas ausentes: {', '.join(sorted(missing))}.")
        records = [_record(row, line) for line, row in enumerate(reader, start=2)]

    codes = [record["code"] for record in records]
    if len(codes) != len(set(codes)):
        raise StationFileError("O arquivo tem códigos de estação repetidos.")
    if expected is not None and len(records) != expected:
        raise StationFileError(f"A norma tem {expected} estações; o arquivo tem {len(records)}.")
    return records


def save_stations(model, records: list[dict], norm_reference: str) -> tuple[int, int]:
    """update_or_create pelo código. Devolve (criadas, atualizadas)."""
    created = updated = 0
    for record in records:
        _, was_created = model.objects.update_or_create(
            code=record["code"],
            defaults={**{k: v for k, v in record.items() if k != "code"}, "norm_reference": norm_reference},
        )
        created += was_created
        updated += not was_created
    return created, updated
