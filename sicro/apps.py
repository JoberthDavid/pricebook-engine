from django.apps import AppConfig


class SicroConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'sicro'
    verbose_name = 'SICRO'

    def ready(self) -> None:
        from core import files
        from sicro.models import SourceFile

        files.delete_with(SourceFile)
