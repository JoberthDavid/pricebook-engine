"""
Tarefas do Celery: processamento de um arquivo e de uma data-base inteira.

Cada arquivo é lido do S3 e passa pelo parser registrado para a
metodologia e o tipo (ingestion.pipeline). Arquivo com erro não grava
nada e o status continua False; os erros vão para o log e para o
histórico de processamento no banco (ingestion.history).
"""

from datetime import date

import boto3
from celery import shared_task
from celery.utils.log import get_task_logger
from django.conf import settings

from core.models import SourceFile
from ingestion import locks, ordering, pipeline
from structures.choices import ANALITICO

logger = get_task_logger(__name__)


def save_status_file(selected_object: SourceFile) -> bool:
    try:
        selected_object.status = True
        selected_object.save()
        return True
    except Exception:
        logger.exception("%s: não foi possível marcar como processado", selected_object)
        return False


# O nome é fixado no nome antigo (antes da separação em apps), para que
# mensagens já na fila do Redis durante um deploy continuem sendo
# reconhecidas pelo worker.
@shared_task(name="core.tasks.process_file_in_background")
def process_file_in_background(id: int) -> bool:
    selected_object = SourceFile.objects.get(id=id)
    key_file = str(selected_object.source_file)

    # O analítico consulta os itens e as composições dos sintéticos da
    # mesma data-base. Sem eles, a gravação seria recusada.
    if selected_object.type_file == ANALITICO:
        missing = ordering.missing_synthetics(selected_object)
        if missing:
            message = "analítico recusado; faltam os sintéticos processados da data-base: " + ", ".join(missing)
            logger.error("%s: %s", selected_object, message)
            pipeline.refuse_without_parsing(selected_object, message)
            return False

    s3 = boto3.client(
        "s3",
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_S3_REGION_NAME,
    )
    response = s3.get_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=key_file)
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    logger.info(
        "S3 %s/%s (%s): status %s", settings.AWS_STORAGE_BUCKET_NAME, key_file, settings.AWS_S3_REGION_NAME, status
    )

    try:
        pipeline.process(response["Body"].read(), selected_object)
    except pipeline.IngestionRefused:
        return False

    return save_status_file(selected_object)


@shared_task(name="ingestion.tasks.process_data_base")
def process_data_base(methodology: str, data_base: str) -> dict:
    """
    Processa os arquivos pendentes de uma data-base, na ordem de
    ingestion.ordering (sintéticos antes do analítico), um de cada vez.
    Para no primeiro que falhar. A trava impede duas execuções da mesma
    data-base ao mesmo tempo.

    `data_base` em ISO (AAAA-MM-DD), porque o Celery serializa em JSON.
    """
    day = date.fromisoformat(data_base)
    summary = {"methodology": methodology, "data_base": data_base, "processed": [], "failed": None, "busy": False}
    try:
        with locks.data_base_lock(methodology, day):
            for source_file in ordering.pending_files(methodology, day):
                try:
                    ok = process_file_in_background(source_file.pk)
                except Exception:
                    logger.exception("%s: erro ao processar %s", data_base, source_file)
                    ok = False
                if ok:
                    summary["processed"].append(source_file.pk)
                    continue
                summary["failed"] = source_file.pk
                logger.error("%s: processamento interrompido em %s", data_base, source_file)
                break
    except locks.DataBaseBusy as busy:
        logger.warning("%s", busy)
        summary["busy"] = True
    logger.info(
        "data-base %s %s: %d arquivo(s) processado(s)%s",
        methodology,
        data_base,
        len(summary["processed"]),
        "" if summary["failed"] is None else f", interrompido no arquivo {summary['failed']}",
    )
    return summary

