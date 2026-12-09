from django.apps import AppConfig


class ParsersConfig(AppConfig):
    """App sem models. Os parsers são registrados pelos apps de metodologia."""

    name = "parsers"
    verbose_name = "Parsers de planilhas"
