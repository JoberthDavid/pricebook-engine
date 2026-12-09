from django.apps import AppConfig


class ParsersSicroConfig(AppConfig):
    name = "parsers_sicro"
    verbose_name = "Parsers do SICRO"

    def ready(self) -> None:
        from parsers import registry
        from parsers_sicro import all_parsers

        from parsers_sicro.identify import identify

        for parser in all_parsers():
            registry.register(parser)
        registry.register_identifier(identify)
