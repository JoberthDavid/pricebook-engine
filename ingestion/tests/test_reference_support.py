"""
Testes das partes puras dos testes de referência (casos e comparação).
Não usam banco.
"""

from __future__ import annotations

import gzip
import json
from datetime import date

import pytest

from ingestion.reference import compare
from ingestion.reference.cases import (
    InvalidManifest,
    discover_cases,
    load_case,
)


def _file(name="SI.xlsx", **overrides):
    entry = {
        "file": name,
        "methodology": "SC",
        "uf": "GO",
        "type_system": "ON",
        "type_file": "SI",
        "data_base": "2023-01-01",
    }
    entry.update(overrides)
    return entry


def _write_case(root, name, files, description="caso de teste"):
    path = root / name
    path.mkdir()
    (path / "manifest.json").write_text(
        json.dumps({"description": description, "files": files}), encoding="utf-8"
    )
    return path


# ----------------------------------------------------------------------
# cases
# ----------------------------------------------------------------------


def test_load_case_keeps_processing_order(tmp_path):
    path = _write_case(
        tmp_path,
        "go-2023-01",
        [_file("SI.xlsx"), _file("MA.xlsx", type_file="MA", type_system="NA"), _file("AN.xlsx", type_file="AN")],
    )

    case = load_case(path)

    assert case.name == "go-2023-01"
    assert case.description == "caso de teste"
    assert [f.file for f in case.files] == ["SI.xlsx", "MA.xlsx", "AN.xlsx"]
    assert [f.type_file for f in case.files] == ["SI", "MA", "AN"]
    assert case.files[0].data_base == date(2023, 1, 1)


@pytest.mark.parametrize(
    "entry, message",
    [
        ({"file": "SI.xlsx"}, "sem os campos"),
        (_file(type_file="XX"), "type_file inválido"),
        (_file(type_system="XX"), "type_system inválido"),
        (_file(methodology="XX"), "methodology inválida"),
        (_file(data_base="01/2023"), "AAAA-MM-DD"),
        (_file("../SI.xlsx"), "só o nome do arquivo"),
    ],
)
def test_load_case_rejects_invalid_entries(tmp_path, entry, message):
    path = _write_case(tmp_path, "caso", [entry])
    with pytest.raises(InvalidManifest, match=message):
        load_case(path)


def test_load_case_rejects_empty_and_repeated_files(tmp_path):
    with pytest.raises(InvalidManifest, match="lista não vazia"):
        load_case(_write_case(tmp_path, "vazio", []))
    with pytest.raises(InvalidManifest, match="repetidos"):
        load_case(_write_case(tmp_path, "repetido", [_file("SI.xlsx"), _file("SI.xlsx")]))


def test_locate_uses_case_dir_then_external_dir(tmp_path, monkeypatch):
    cases = tmp_path / "cases"
    cases.mkdir()
    path = _write_case(cases, "caso", [_file("SI.xlsx"), _file("AN.xlsx", type_file="AN")])
    (path / "SI.xlsx").write_bytes(b"local")

    external = tmp_path / "externo"
    monkeypatch.delenv("PRICEBOOK_REFERENCE_FILES", raising=False)
    case = load_case(path)
    assert case.missing_files() == ["AN.xlsx"]

    (external / "caso").mkdir(parents=True)
    (external / "caso" / "AN.xlsx").write_bytes(b"externo")
    monkeypatch.setenv("PRICEBOOK_REFERENCE_FILES", str(external))

    assert case.missing_files() == []
    assert case.locate(case.files[0]) == path / "SI.xlsx"
    assert case.locate(case.files[1]) == external / "caso" / "AN.xlsx"


def test_discover_cases_is_sorted_and_tolerates_missing_root(tmp_path):
    assert discover_cases(tmp_path / "nao-existe") == []
    _write_case(tmp_path, "b", [_file()])
    _write_case(tmp_path, "a", [_file()])
    (tmp_path / "sem-manifest").mkdir()
    assert [c.name for c in discover_cases(tmp_path)] == ["a", "b"]


# ----------------------------------------------------------------------
# compare
# ----------------------------------------------------------------------


SNAPSHOT = {
    "format_version": 1,
    "items": [
        {"code": "P9824", "source_files": ["SC/GO/2023-01-01/ON/MO"]},
        {"code": "0919013", "source_files": ["SC/GO/2023-01-01/ON/SI"]},
    ],
    "monetary_values": [
        {"code": "0919013", "value": "125.5000"},
    ],
}


def test_write_and_read_round_trip_and_are_deterministic(tmp_path):
    first, second = tmp_path / "a.json.gz", tmp_path / "b.json.gz"
    compare.write(SNAPSHOT, first)
    reordered = dict(SNAPSHOT, items=list(reversed(SNAPSHOT["items"])))
    compare.write(reordered, second)

    assert first.read_bytes() == second.read_bytes()
    loaded = compare.read(first)
    assert compare.diff(SNAPSHOT, loaded) == []
    # Códigos continuam texto, com zeros à esquerda.
    assert {i["code"] for i in loaded["items"]} == {"P9824", "0919013"}


def test_dump_has_one_record_per_line():
    text = compare.dumps(SNAPSHOT).decode("utf-8")
    assert json.loads(text) == {
        **SNAPSHOT,
        "items": compare.sort_records(SNAPSHOT["items"]),
    }
    assert '  {"code":"0919013","source_files":["SC/GO/2023-01-01/ON/SI"]},' in text.splitlines()


def test_written_file_is_plain_gzip(tmp_path):
    path = tmp_path / "expected.json.gz"
    compare.write(SNAPSHOT, path)
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        assert json.load(handle)["format_version"] == 1


def test_diff_ignores_order():
    actual = dict(SNAPSHOT, items=list(reversed(SNAPSHOT["items"])))
    assert compare.diff(SNAPSHOT, actual) == []


def test_diff_reports_missing_and_extra_records():
    actual = dict(SNAPSHOT, monetary_values=[{"code": "0919013", "value": "125.5001"}])

    report = compare.diff(SNAPSHOT, actual)

    assert report[0] == (
        "[monetary_values] referência: 1 registros, resultado: 1; 1 faltando, 1 sobrando"
    )
    assert report[1] == '  - {"code":"0919013","value":"125.5000"}'
    assert report[2] == '  + {"code":"0919013","value":"125.5001"}'


def test_diff_counts_duplicates():
    expected = {"rows": [{"a": 1}, {"a": 1}]}
    assert compare.diff(expected, {"rows": [{"a": 1}]})[0].endswith("1 faltando, 0 sobrando")


def test_diff_reports_sections_and_scalars():
    report = compare.diff(
        {"format_version": 1, "units": []},
        {"format_version": 2, "items": []},
    )
    assert report == [
        "[format_version] esperado 1, obtido 2",
        "[items] seção nova, que não existe na referência",
        "[units] seção ausente no resultado",
    ]


def test_diff_limits_examples():
    expected = {"rows": [{"n": i} for i in range(15)]}
    report = compare.diff(expected, {"rows": []}, examples=3)
    assert len(report) == 1 + 3 + 1
    assert report[-1] == "  - ... mais 12"
