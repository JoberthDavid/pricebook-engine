"""
Ordem de processamento dos arquivos de uma data-base (fase 9).

Os sintéticos vêm antes do analítico, que consulta os itens e as
composições gravados por eles. Dentro do mesmo tipo, onerado antes de
desonerado. É a ordem do caso de referência df-2023-07.

Uma data-base é identificada por metodologia e data, como nas consultas
do processamento (que filtram por `source_files__data_base`). Ela reúne o
analítico do mês (um só, para todas as UFs) e os sintéticos de cada UF.
"""

from __future__ import annotations

from datetime import date

from sicro.models import SourceFile
from structures.choices import (
    ANALITICO,
    DESONERADO,
    EQUIPAMENTO,
    MAODEOBRA,
    MATERIAL,
    NAO_APLICAVEL,
    ONERADO,
    SINTETICO,
)

SYNTHETIC_TYPES = (SINTETICO, MATERIAL, MAODEOBRA, EQUIPAMENTO)
TYPE_ORDER = {type_file: position for position, type_file in enumerate((*SYNTHETIC_TYPES, ANALITICO))}
SYSTEM_ORDER = {ONERADO: 0, DESONERADO: 1, NAO_APLICAVEL: 2}


def processing_key(source_file: SourceFile) -> tuple[int, int, int]:
    return (
        TYPE_ORDER.get(source_file.type_file, len(TYPE_ORDER)),
        SYSTEM_ORDER.get(source_file.type_system, len(SYSTEM_ORDER)),
        source_file.pk,
    )


def pending_files(methodology: str, data_base: date) -> list[SourceFile]:
    """Arquivos ainda não processados da data-base, na ordem de processamento."""
    files = SourceFile.objects.filter(methodology=methodology, data_base=data_base, status=False)
    return sorted(files, key=processing_key)


def missing_synthetics(source_file: SourceFile) -> list[str]:
    """
    Tipos de sintético ainda não processados na data-base do arquivo, em
    qualquer UF. O analítico é a estrutura do mês, igual em todas as UFs:
    para gravá-lo, basta que cada tipo de sintético tenha sido processado
    em alguma UF (de onde vêm os itens e as descrições que ele cita).
    """
    processed = set(
        SourceFile.objects.filter(
            methodology=source_file.methodology,
            data_base=source_file.data_base,
            type_file__in=SYNTHETIC_TYPES,
            status=True,
        ).values_list("type_file", flat=True)
    )
    return [type_file for type_file in SYNTHETIC_TYPES if type_file not in processed]
