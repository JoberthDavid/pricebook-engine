from django.apps import AppConfig


class IndicesConfig(AppConfig):
    name = "indices"
    verbose_name = "Índices de reajustamento"

    def ready(self) -> None:
        import workers
        from indices import jobs, queue_status

        workers.register("indices", jobs.drain, status=queue_status.describe)
