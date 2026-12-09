"""
Parsers do SICRO (DNIT): sintéticos (SI, MA, MO, EQ) e analítico (AN),
em xlsx e em PDF.

App plug-in: registra os seus parsers no registro do núcleo `parsers`
quando o Django carrega os apps. Tirar o app do INSTALLED_APPS tira os
parsers do SICRO. Python puro, exceto `apps.py`.
"""


def all_parsers() -> list:
    """Instâncias dos parsers do SICRO, na ordem em que são registrados."""
    from parsers_sicro.analytic import SicroAnalyticParser
    from parsers_sicro.pdf_analytic import SicroAnalyticPdfParser
    from parsers_sicro.pdf_synthetic import (
        SicroCompositionsPdfParser,
        SicroEquipmentPdfParser,
        SicroMaterialsPdfParser,
        SicroWorkmenPdfParser,
    )
    from parsers_sicro.synthetic import (
        SicroCompositionsParser,
        SicroEquipmentParser,
        SicroMaterialsParser,
        SicroWorkmenParser,
    )

    return [
        SicroCompositionsParser(),
        SicroMaterialsParser(),
        SicroWorkmenParser(),
        SicroEquipmentParser(),
        SicroAnalyticParser(),
        SicroCompositionsPdfParser(),
        SicroMaterialsPdfParser(),
        SicroWorkmenPdfParser(),
        SicroEquipmentPdfParser(),
        SicroAnalyticPdfParser(),
    ]
