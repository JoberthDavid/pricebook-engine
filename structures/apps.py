from django.apps import AppConfig


class StructuresConfig(AppConfig):
    """App sem models nem migrations (decisão D1 da proposta)."""

    name = "structures"
    verbose_name = "Estruturas de dados do parser"
