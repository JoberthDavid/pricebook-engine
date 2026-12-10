from django.apps import AppConfig


class AnpConfig(AppConfig):
    name = "anp"
    verbose_name = "Preços ANP de asfaltos"

    def ready(self) -> None:
        import workers
        from core import files, uploads
        from anp import jobs, queue_status
        from anp.models import PricePublication

        workers.register("anp", jobs.drain, status=queue_status.describe)
        files.delete_with(PricePublication)
        uploads.register(jobs.source())
