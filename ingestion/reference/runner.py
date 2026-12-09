"""
Processa um caso de referência pelo caminho de produção.

Cada planilha entra na fila do banco e é processada pelas mesmas funções
do worker (`ingestion.jobs.claim_next` e `run_job`). Só a leitura do
storage é substituída: `jobs.read_content` devolve os bytes do arquivo
local, em vez de buscar no S3.
"""

from __future__ import annotations

from unittest import mock

from core.models import SourceFile
from ingestion import jobs
from ingestion.reference.cases import ReferenceCase


def run_case(case: ReferenceCase) -> None:
    """
    Processa as planilhas na ordem do manifest, uma de cada vez, como
    acontece quando são enviadas pelo admin. Precisa de um banco vazio.
    """
    contents: dict[str, bytes] = {}

    def read_local(source_file: SourceFile) -> bytes:
        return contents[str(source_file.source_file)]

    with mock.patch.object(jobs, "read_content", side_effect=read_local):
        for reference_file in case.files:
            path = case.locate(reference_file)
            if path is None:
                raise FileNotFoundError(f"{case.name}: {reference_file.file} não encontrado")

            source_file = SourceFile.objects.create(
                methodology=reference_file.methodology,
                uf=reference_file.uf,
                type_system=reference_file.type_system,
                type_file=reference_file.type_file,
                data_base=reference_file.data_base,
                source_file=f"reference/{case.name}/{reference_file.file}",
            )
            contents[str(source_file.source_file)] = path.read_bytes()

            queued = jobs.enqueue_file(source_file)
            run = jobs.claim_next()
            if queued is None or run is None or run.pk != queued.pk:
                raise RuntimeError(f"{case.name}: {reference_file.file} não foi o próximo da fila")
            if not jobs.run_job(run):
                raise RuntimeError(f"{case.name}: falha ao processar {reference_file.file}")
