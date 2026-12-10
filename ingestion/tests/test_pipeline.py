"""
Processamento: parser + gravação (fases 5 e 6).

O resultado em arquivos reais é garantido pelo teste de referência. Aqui
ficam os comportamentos que a referência não exercita: recusa de arquivo
com erro, tudo ou nada, repetição, linhas duplicadas e o processamento pela fila.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest import mock

import pytest

from sicro.models import GenericDescription, GenericItem, MonetaryValue, SourceFile, Unit
from ingestion import jobs, pipeline
from parsers.testing import xlsx as make_xlsx

pytest.importorskip("python_calamine")

DATA_BASE = date(2023, 7, 1)


def xlsx(rows) -> bytes:
    return make_xlsx(rows)


def source_file(type_file="SI", type_system="ON", name=None) -> SourceFile:
    return SourceFile.objects.create(
        methodology="SC",
        uf="DF",
        type_system=type_system,
        type_file=type_file,
        data_base=DATA_BASE,
        source_file=name or f"teste/{type_file}-{type_system}.xlsx",
    )


SI_ROWS = [
    ["Código", "Descrição do Serviço", "Unidade", "Custo Unitário"],
    ["0307731", "Aparelho de apoio", "dm³", 116.68],
    ["4011209", "Base de solo", "m³", 12.5],
]


def run_task(sf: SourceFile, content: bytes) -> bool:
    """Coloca o arquivo na fila e o processa como o worker, com o conteúdo dado."""
    jobs.enqueue_file(sf)
    run = jobs.claim_next()
    assert run is not None and run.source_file == sf
    with mock.patch.object(jobs, "read_content", return_value=content):
        return jobs.run_job(run)


# ----------------------------------------------------------------------
# Gravação
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_synthetic_is_written_like_the_old_path():
    sf = source_file("SI")

    report = pipeline.process(xlsx(SI_ROWS), sf)

    assert (report.items, report.descriptions, report.monetary_values) == (2, 2, 2)
    item = GenericItem.objects.get(code="0307731")
    assert list(item.source_files.all()) == [sf]
    (description,) = item.descriptions.all()
    assert (description.description, description.group) == ("Aparelho de apoio", "CO")
    assert list(description.source_files.all()) == [sf]
    value = MonetaryValue.objects.get(generic_item=item)
    assert (value.monetary_value, value.classification, value.group, value.type_system) == (
        Decimal("116.6800"),
        "PC",
        "CO",
        "ON",
    )
    assert value.unit == Unit.objects.get(unit="dm³") and value.source_file == sf


@pytest.mark.django_db
def test_materials_are_recorded_with_system_na():
    sf = source_file("MA", "ON")
    pipeline.process(xlsx([["M0003", "Aço CA 25", "kg", 7.688]]), sf)

    value = MonetaryValue.objects.get(generic_item__code="M0003")
    assert (value.type_system, value.group, value.classification) == ("NA", "MA", "CT")


@pytest.mark.django_db
def test_shared_description_keeps_the_first_group():
    # "Concreto" é a descrição de uma composição e de um material em DF 07/2023.
    pipeline.process(xlsx([["1110000", "Concreto", "m³", 500]]), source_file("SI"))
    pipeline.process(xlsx([["M3504", "Concreto", "m³", 400]]), source_file("MA", "NA"))

    description = GenericDescription.objects.get(description="Concreto")
    assert description.group == "CO"
    assert sorted(item.code for item in description.generic_items.all()) == ["1110000", "M3504"]
    assert description.source_files.count() == 2


@pytest.mark.django_db
def test_duplicate_rows_keep_the_first_value():
    sf = source_file("SI")
    report = pipeline.process(
        xlsx(SI_ROWS[:2] + [["0307731", "Aparelho de apoio", "dm³", 999]]),
        sf,
    )

    assert len(report.warnings) == 1
    assert GenericItem.objects.count() == 1
    assert MonetaryValue.objects.get().monetary_value == Decimal("116.6800")


@pytest.mark.django_db
def test_processing_the_same_file_twice_changes_nothing():
    sf = source_file("SI")
    pipeline.process(xlsx(SI_ROWS), sf)
    counts = (GenericItem.objects.count(), GenericDescription.objects.count(), MonetaryValue.objects.count())

    pipeline.process(xlsx(SI_ROWS), sf)

    assert (GenericItem.objects.count(), GenericDescription.objects.count(), MonetaryValue.objects.count()) == counts


# ----------------------------------------------------------------------
# Recusa e tudo ou nada
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_file_with_errors_is_refused_and_nothing_is_written():
    sf = source_file("SI")
    rows = SI_ROWS + [["4011210", "Valor inválido", "m³", "R$ 5"]]

    with pytest.raises(pipeline.IngestionRefused) as refused:
        pipeline.process(xlsx(rows), sf)

    assert [issue.origin.row for issue in refused.value.issues] == [4]
    assert GenericItem.objects.count() == Unit.objects.count() == 0


@pytest.mark.django_db
def test_failure_in_the_middle_rolls_back_everything():
    sf = source_file("SI")
    with mock.patch.object(MonetaryValue.objects, "bulk_create", side_effect=RuntimeError("falha simulada")):
        with pytest.raises(RuntimeError):
            pipeline.process(xlsx(SI_ROWS), sf)

    assert GenericItem.objects.count() == GenericDescription.objects.count() == Unit.objects.count() == 0


# ----------------------------------------------------------------------
# Worker e chave por tipo de arquivo
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_task_processes_and_sets_status():
    sf = source_file("SI")

    assert run_task(sf, xlsx(SI_ROWS)) is True

    sf.refresh_from_db()
    assert sf.status is True
    assert GenericItem.objects.count() == 2


@pytest.mark.django_db
def test_task_refuses_file_with_errors_and_keeps_status_false():
    sf = source_file("SI")

    assert run_task(sf, xlsx(SI_ROWS + [["ABC", "x", "un", 1]])) is False

    sf.refresh_from_db()
    assert sf.status is False
    assert GenericItem.objects.count() == 0


def test_old_settings_are_gone():
    from django.conf import settings

    assert not hasattr(settings, "PRICEBOOK_NEW_PIPELINE")
    assert not hasattr(settings, "PRICEBOOK_READER")


# ----------------------------------------------------------------------
# Analítico (fase 6)
# ----------------------------------------------------------------------

N = None
BANNER = "SISTEMA DE CUSTOS REFERENCIAIS DE OBRAS - SICRO"


def analytic_rows(extra_material="M0798"):
    return [
        ["CGCIT", N, N, N, N, N, N, N, "DNIT"],
        [BANNER, N, N, "Distrito Federal"],
        ["Custo Unitário de Referência", N, N, "Julho/2023", N, N, "Produção da equipe ", 2, "m³"],
        ["1000001", "Base de concreto", N, N, N, N, N, "Valores em reais (R$)"],
        ["E9571", "Betoneira - linha do analítico", 1, 0.5, 0.5, 1.2, 0.4, N, 1.0],
        ["P9821", "Pedreiro", 2, "h", N, 27.5638, N, N, 55.1276],
        [extra_material, "Apoio de neoprene", 1, "dm³", N, 86.9343, N, N, 86.9343],
        ["1107892", "Concreto", 0.25, "m³", N, 400, N, N, 100],
        ["M0798", "Apoio - Caminhão", "5914655", 0.0032, "t", N, 32.08, N, 0.1027],
        ["M0798", "Apoio - Caminhão", 0.0032, "tkm", "5914449", "5914464", "5914479"],
    ]


def small_data_base():
    pipeline.process(
        xlsx(
            [
                ["1000001", "Base de concreto", "m³", 500],
                ["1107892", "Concreto", "m³", 400],
                ["5914655", "Transporte tempo fixo", "t", 32.08],
                ["5914449", "Transporte LN", "tkm", 1],
                ["5914464", "Transporte RP", "tkm", 1],
                ["5914479", "Transporte PV", "tkm", 1],
            ]
        ),
        source_file("SI"),
    )
    pipeline.process(xlsx([["M0798", "Apoio de neoprene", "dm³", 86.9343]]), source_file("MA", "NA"))
    pipeline.process(xlsx([["P9821", "Pedreiro", "h", 10, 1.5, 27.5638, 0]]), source_file("MO"))
    pipeline.process(xlsx([["E9571", "Betoneira", 1, 2, 3, 4, 5, 6, 7, 1.2, 0.4]]), source_file("EQ"))
    return source_file("AN")


@pytest.mark.django_db
def test_analytic_is_written_like_the_old_path():
    from sicro.models import (
        AuxiliaryActivityItem,
        Composition,
        EquipmentItem,
        MaterialItem,
        TransportItem,
        WorkmanItem,
    )

    an = small_data_base()
    report = pipeline.process(xlsx(analytic_rows()), an)

    assert (report.compositions, report.inputs) == (1, 8)
    composition = Composition.objects.get()
    assert (composition.generic_item.code, composition.unit.unit, composition.fic, composition.production) == (
        "1000001",
        "m³",
        Decimal(0),
        Decimal(2),
    )
    assert (composition.composition_group, composition.generic_description.description) == ("10", "Base de concreto")
    assert list(composition.source_files.all()) == [an]

    equipment = EquipmentItem.objects.get()
    assert (equipment.unit.unit, equipment.input_use, equipment.input_group) == ("h", Decimal("0.5"), "EQ")
    # A descrição gravada é a do item na data-base, não o texto da linha do analítico.
    assert equipment.generic_description.description == "Betoneira"
    assert WorkmanItem.objects.get().input_quantity == Decimal(2)
    assert MaterialItem.objects.get().unit.unit == "dm³"
    assert AuxiliaryActivityItem.objects.get().generic_item.code == "1107892"
    transports = sorted(
        (t.input_group, t.generic_item.code, t.proprietary_item.code, t.unit.unit) for t in TransportItem.objects.all()
    )
    assert transports == [
        ("LN", "5914449", "M0798", "tkm"),
        ("PV", "5914479", "M0798", "tkm"),
        ("RP", "5914464", "M0798", "tkm"),
        ("TF", "5914655", "M0798", "t"),
    ]
    assert all(list(t.source_files.all()) == [an] for t in TransportItem.objects.all())

    # Processar de novo não duplica nada.
    pipeline.process(xlsx(analytic_rows()), an)
    assert Composition.objects.count() == 1 and TransportItem.objects.count() == 4


@pytest.mark.django_db
def test_analytic_with_unknown_code_is_refused_and_nothing_is_written():
    from sicro.models import Composition, MaterialItem

    an = small_data_base()
    with pytest.raises(pipeline.IngestionRefused) as refused:
        pipeline.process(xlsx(analytic_rows(extra_material="M9999")), an)

    (issue,) = refused.value.issues
    assert "insumo M9999 (MA) não existe na data-base" in issue.message
    assert issue.origin.row == 7
    assert Composition.objects.count() == MaterialItem.objects.count() == 0


@pytest.mark.django_db
def test_analytic_without_synthetics_is_refused():
    with pytest.raises(pipeline.IngestionRefused) as refused:
        pipeline.process(xlsx(analytic_rows()), source_file("AN"))
    messages = [issue.message for issue in refused.value.issues]
    assert any("não está no sintético de composições da data-base" in m for m in messages)


@pytest.mark.django_db
def test_analytic_that_skips_bad_compositions_writes_the_others():
    """Analítico em PDF: composição com referência ausente é pulada, com aviso."""
    from dataclasses import replace

    from sicro.models import Composition

    an = small_data_base()
    parsed = pipeline.parse(xlsx(analytic_rows()), an)
    (good,) = parsed.compositions
    material = next(record for record in good.inputs if record.kind == "MA")
    bad = replace(good, code="1107892", description="Concreto", inputs=(replace(material, code="M9999"),))
    result = replace(parsed, compositions=(good, bad), skip_bad_compositions=True, skipped=("0000001",))

    report = pipeline.ingest(result, an)

    assert (report.compositions, report.inputs, report.skipped_compositions) == (1, 8, 2)
    assert [c.generic_item.code for c in Composition.objects.all()] == ["1000001"]
    (warning,) = [w for w in report.warnings if "ignorada" in w.message]
    assert warning.message.startswith("composição 1107892 ignorada: ") and "insumo M9999 (MA)" in warning.message
    assert "2 composição(ões) ignorada(s)" in str(report)


@pytest.mark.django_db
def test_analytic_that_skips_bad_compositions_is_refused_when_none_is_left():
    from dataclasses import replace

    an = small_data_base()
    parsed = pipeline.parse(xlsx(analytic_rows(extra_material="M9999")), an)
    with pytest.raises(pipeline.IngestionRefused):
        pipeline.ingest(replace(parsed, skip_bad_compositions=True), an)
