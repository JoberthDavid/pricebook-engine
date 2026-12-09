"""
Processa um caso de referência pelo caminho de produção.

Cada planilha passa por `ingestion.tasks.process_file_in_background`, a
mesma função que o Celery executa. Só o S3 é substituído: o cliente
boto3 devolve os bytes do arquivo local. Assim, quando a fase 5 trocar a
chamada dentro de `tasks.py`, estes testes passam a cobrir o caminho
novo sem nenhuma mudança aqui.
"""

from __future__ import annotations

import io
from unittest import mock

from core.models import SourceFile
from ingestion import tasks
from ingestion.reference.cases import ReferenceCase


class _FakeS3:
    def __init__(self, contents: dict[str, bytes]):
        self._contents = contents

    def get_object(self, Bucket: str, Key: str) -> dict:  # noqa: N803 (assinatura do boto3)
        return {
            "Body": io.BytesIO(self._contents[Key]),
            "ResponseMetadata": {"HTTPStatusCode": 200},
        }


def run_case(case: ReferenceCase) -> None:
    """
    Processa as planilhas na ordem do manifest, uma de cada vez, como
    acontece quando são enviadas pelo admin. Precisa de um banco vazio.
    """
    contents: dict[str, bytes] = {}
    fake_s3 = _FakeS3(contents)

    with mock.patch.object(tasks.boto3, "client", return_value=fake_s3):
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

            if not tasks.process_file_in_background(source_file.pk):
                raise RuntimeError(f"{case.name}: falha ao processar {reference_file.file}")
