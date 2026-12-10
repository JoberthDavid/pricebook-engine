from django.apps import AppConfig


class AnpConfig(AppConfig):
    name = "anp"
    verbose_name = "Preços ANP de asfaltos"

    def ready(self) -> None:
        import workers
        from anp import jobs, queue_status

        workers.register("anp", jobs.drain, status=queue_status.describe)
