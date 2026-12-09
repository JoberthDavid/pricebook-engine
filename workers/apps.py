from django.apps import AppConfig


class WorkersConfig(AppConfig):
    """Execução em segundo plano, independente do negócio (veja workers/__init__.py)."""

    name = "workers"
    verbose_name = "Execução em segundo plano"
