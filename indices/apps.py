from django.apps import AppConfig


class IndicesConfig(AppConfig):
    name = "indices"
    verbose_name = "Índices de reajustamento"

    def ready(self) -> None:
        import workers
        from core import files
        from indices import jobs, queue_status
        from indices.models import IndexPublication

        workers.register("indices", jobs.drain, status=queue_status.describe)
        files.delete_with(IndexPublication)
