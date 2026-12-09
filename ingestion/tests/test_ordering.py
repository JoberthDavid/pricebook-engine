"""
Ordem de processamento dos arquivos de uma data-base (fase 9a de
docs/arquitetura-parser.md). A fila e a ação do admin estão em
test_jobs.py.
"""

from __future__ import annotations

from datetime import date
import pytest

from core.models import SourceFile
from ingestion import ordering

DATA_BASE = date(2023, 7, 1)


def make(type_file, type_system="ON", status=False, data_base=DATA_BASE, methodology="SC"):
    return SourceFile.objects.create(
        methodology=methodology,
        uf="DF",
        type_system=type_system,
        type_file=type_file,
        data_base=data_base,
        status=status,
        source_file=f"teste/{methodology}-{data_base}-{type_file}-{type_system}.xlsx",
    )


# ----------------------------------------------------------------------
# Ordem
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_pending_files_put_synthetics_before_analytic():
    # Criados fora de ordem, como num upload qualquer.
    an = make("AN")
    eq_ds = make("EQ", "DS")
    si = make("SI")
    mo_ds = make("MO", "DS")
    ma = make("MA", "NA")
    eq_on = make("EQ", "ON")
    mo_on = make("MO", "ON")
    make("MA", "ON", status=True)  # já processado: fica de fora
    make("SI", data_base=date(2023, 8, 1))  # outra data-base
    make("SI", methodology="SN")  # outra metodologia

    assert ordering.pending_files("SC", DATA_BASE) == [si, ma, mo_on, mo_ds, eq_on, eq_ds, an]


@pytest.mark.django_db
def test_missing_synthetics():
    an = make("AN")
    assert ordering.missing_synthetics(an) == ["SI", "MA", "MO", "EQ"]

    make("SI", status=True)
    make("MA", "NA", status=True)
    make("MO", status=False)  # enviado, mas não processado
    assert ordering.missing_synthetics(an) == ["MO", "EQ"]

    SourceFile.objects.filter(type_file="MO").update(status=True)
    make("EQ", "DS", status=True)
    assert ordering.missing_synthetics(an) == []
