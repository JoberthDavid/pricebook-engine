from django.apps import AppConfig


class ValidationsConfig(AppConfig):
    name = "validations"
    verbose_name = "Validação das composições (composition-engine)"

    def ready(self) -> None:
        import workers
        from validations import jobs

        # O worker (app workers) processa os pedidos de validação.
        workers.register("validations", jobs.drain)
