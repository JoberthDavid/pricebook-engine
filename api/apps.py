from django.apps import AppConfig


class ApiConfig(AppConfig):
    """API REST de consulta (somente leitura). Os models ficam no core."""

    name = "api"
    verbose_name = "API REST"
