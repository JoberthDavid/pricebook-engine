from django.apps import AppConfig


class IngestionConfig(AppConfig):
    """
    Entrada das planilhas: fila de processamento e worker, admin do SourceFile e,
    a partir da fase 5, a gravação dos registros dos parsers no banco.
    Os models ficam no core.
    """

    name = "ingestion"
    verbose_name = "Ingestão de planilhas"
