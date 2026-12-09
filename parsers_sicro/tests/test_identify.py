"""Identificação das planilhas do SICRO pelo conteúdo (fase 9b)."""

import io
from datetime import date
from pathlib import Path

import openpyxl
import pytest

from parsers.base import Identification
from parsers_sicro.identify import fold, identify

pytest.importorskip("python_calamine")

CASE = Path(__file__).resolve().parents[2] / "ingestion" / "tests" / "reference_cases" / "df-2023-07"
BANNER = "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO"


def xlsx(rows, sheet="Sheet1") -> bytes:
    workbook = openpyxl.Workbook()
    workbook.active.title = sheet
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize(
    "file_name, type_file, type_system",
    [
        ("SI.xlsx", "SI", "ON"),
        ("MA.xlsx", "MA", "NA"),
        ("MO-ON.xlsx", "MO", "ON"),
        ("MO-DS.xlsx", "MO", "DS"),
        ("EQ-ON.xlsx", "EQ", "ON"),
        ("EQ-DS.xlsx", "EQ", "DS"),
        ("AN.xlsx", "AN", "ON"),
    ],
)
@pytest.mark.parametrize("reader", ["calamine", "openpyxl"])
def test_real_files_match_the_reference_manifest(file_name, type_file, type_system, reader):
    found = identify((CASE / file_name).read_bytes(), reader)

    assert found.ingestible
    assert (found.methodology, found.type_file, found.type_system, found.uf, found.data_base) == (
        "SC",
        type_file,
        type_system,
        "DF",
        date(2023, 7, 1),
    )


def test_report_names():
    assert identify((CASE / "EQ-DS.xlsx").read_bytes()).report == "Sintético de Equipamentos com desoneração"
    assert identify((CASE / "AN.xlsx").read_bytes()).report == "Analítico de Composições de Custos"


def test_social_charges_are_ignored():
    content = xlsx(
        [
            ["CGCIT", BANNER],
            [],
            [],
            ["Distrito Federal - Julho/2023"],
            ["Com desoneração"],
            [],
            ["Código", "Descrição", "Unid.", "Encargos Sociais (%)"],
        ],
        sheet="Encargos",
    )
    found = identify(content)
    assert not found.ingestible and "Encargos Sociais" in found.ignored


def test_price_origin_is_ignored():
    content = xlsx(
        [
            [None, None, None, "Planilha de Origem Metodológica de Preço - Ref.Julho de 2023"],
            [],
            [],
            [],
            ["CÓDIGO", "DESCRIÇÃO DO ITEM", "UNIDADE DO ITEM", "AC"],
        ],
        sheet="ENTREGA",
    )
    found = identify(content)
    assert found == Identification(
        "SC", report="Origem de Preços", ignored="o sistema não ingere o relatório de Origem de Preços"
    )


def test_other_spreadsheets_are_not_recognized():
    assert identify(xlsx([["Nome", "Valor"], ["a", 1]])) is None


def test_sicro_report_without_known_layout():
    found = identify(xlsx([["CGCIT", BANNER], [None, "Goiás - Janeiro/2024"], ["x", "y"]]))
    assert not found.ingestible and found.ignored is None
    assert (found.uf, found.data_base) == ("GO", date(2024, 1, 1))


@pytest.mark.parametrize(
    "header, uf, data_base",
    [
        ("Mato Grosso do Sul - Março/2024", "MS", date(2024, 3, 1)),
        ("Mato Grosso - Março/2024", "MT", date(2024, 3, 1)),
        ("SÃO PAULO - MARCO/2024", "SP", date(2024, 3, 1)),
        ("Rio Grande do Norte - Dezembro / 2022", "RN", date(2022, 12, 1)),
        ("Acre - Outubro/2021", "AC", date(2021, 10, 1)),
        ("Pará", "PA", None),
    ],
)
def test_uf_and_data_base_from_header(header, uf, data_base):
    found = identify(xlsx([["CGCIT", BANNER], [None, header], ["M0003", "Aço CA 25", "kg", 7.688]]))
    assert (found.type_file, found.uf, found.data_base) == ("MA", uf, data_base)


def test_relief_marker_in_its_own_row_or_in_the_same_cell():
    row = ["P9801", "Ajudante", "h", 6.63, 2.0, 19.9, 0]
    separate = identify(xlsx([["CGCIT", BANNER], ["Bahia - Julho/2023"], ["Com desoneração"], row]))
    same_cell = identify(xlsx([["CGCIT", BANNER], ["Bahia - Julho/2023 - Com desoneração"], row]))
    without = identify(xlsx([["CGCIT", BANNER], ["Bahia - Julho/2023"], ["Sem desoneração"], row]))
    assert (separate.type_system, same_cell.type_system, without.type_system) == ("DS", "DS", "ON")


def test_fold():
    assert fold("  Mão   de OBRA ") == "mao de obra"
