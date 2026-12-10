from django.apps import AppConfig


class IngestionConfig(AppConfig):
    """
    Entrada das planilhas: fila de processamento e worker, admin do SourceFile e,
    a partir da fase 5, a gravação dos registros dos parsers no banco.
    O catálogo fica no app sicro; o arquivo, no core.
    """

    name = "ingestion"
    verbose_name = "Ingestão de planilhas"

    def ready(self) -> None:
        import workers
        from core import uploads
        from ingestion import jobs, queue_status, sources

        # O app workers chama esta drenagem quando houver trabalho (o
        # backend decide como: polling, Celery...); `status` descreve a
        # fila na tela "Filas de processamento" do admin.
        workers.register("ingestion", jobs.drain, status=queue_status.describe)
        # Envio pela tela única (admin › Arquivos › "Enviar arquivos").
        uploads.register(sources.source())
