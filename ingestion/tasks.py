from core.usefuls.processing_file import FileXlsxPreparer, FileXlsxProcessor
from core.models import SourceFile
from datetime import date

from ingestion import locks, ordering, pipeline
from structures.choices import ANALITICO

from celery import shared_task
from celery.utils.log import get_task_logger


import boto3
from django.conf import settings


logger = get_task_logger(__name__)


def get_list_of_inputs_of_composition( pdf_content, page_selected: int ) -> list:
    return pdf_content.pages[page_selected].extract_text().split('\n')

def extract_text_from_xlsx_file( response, type_file, source_file ) -> None:
    preparer = FileXlsxPreparer()
    data_frame = preparer.get_data_frame_prepared( response=response, type_file=type_file, source_file=source_file )
    processor = FileXlsxProcessor( data_frame=data_frame, type_file=type_file, source_file=source_file )
    # print(data_frame)

def save_status_file( selected_object: SourceFile ) -> bool:
    try:
        selected_object.status=True
        selected_object.save()
        return True
    except:
        return False

# O nome é fixado no nome antigo (antes da separação em apps), para que
# mensagens já na fila do Redis durante um deploy continuem sendo
# reconhecidas pelo worker.
@shared_task(name="core.tasks.process_file_in_background")
def process_file_in_background( id: int ) -> bool:

    selected_object = SourceFile.objects.get(id=id)
    key_file = str(selected_object.source_file)

    # O analítico consulta os itens e as composições dos sintéticos da
    # mesma data-base. Sem eles, o processamento falharia no meio.
    if selected_object.type_file == ANALITICO:
        missing = ordering.missing_synthetics(selected_object)
        if missing:
            logger.error(
                "%s: analítico recusado; faltam os sintéticos processados da data-base: %s",
                selected_object,
                ", ".join(missing),
            )
            return False

    s3 = boto3.client(
        "s3",
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_S3_REGION_NAME,
    )
    response = s3.get_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=key_file)
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")

    print(f"Bucket: {settings.AWS_STORAGE_BUCKET_NAME}")
    print(f"Region: {settings.AWS_S3_REGION_NAME}")
    print(f"Key: {key_file}")

    if status == 200:
        print(f"Successful S3 get_object response. Status - {status}")
    else:
        print(f"Unsuccessful S3 get_object response. Status - {status}")
    if pipeline.uses_new_pipeline(selected_object.type_file):
        # Caminho novo (parsers + ingestion). Arquivo com erros não grava
        # nada e o status continua False; os erros vão para o log.
        try:
            pipeline.process(response["Body"].read(), selected_object)
        except pipeline.IngestionRefused:
            return False
    else:
        extract_text_from_xlsx_file( response=response, type_file=selected_object.type_file, source_file=selected_object )

    status_file = save_status_file( selected_object= selected_object )

    return status_file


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

