from core.usefuls.processing_file import FileXlsxPreparer, FileXlsxProcessor
from core.models import SourceFile
from ingestion import pipeline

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