"""Validação das composições pelo composition-engine (por composição e SI da UF)."""

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("core", "0003_sourcefile_refactor"),
    ]

    operations = [
        migrations.CreateModel(
            name="CompositionValidation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "status",
                    models.CharField(
                        choices=[("VA", "Validada"), ("DI", "Divergente"), ("ER", "Erro no cálculo")],
                        db_index=True,
                        max_length=2,
                        verbose_name="Situação",
                    ),
                ),
                (
                    "computed_cost",
                    models.DecimalField(
                        blank=True, decimal_places=5, max_digits=18, null=True, verbose_name="Custo calculado"
                    ),
                ),
                (
                    "reference_cost",
                    models.DecimalField(
                        blank=True, decimal_places=5, max_digits=18, null=True, verbose_name="Custo de referência"
                    ),
                ),
                (
                    "difference",
                    models.DecimalField(
                        blank=True,
                        decimal_places=5,
                        max_digits=18,
                        null=True,
                        verbose_name="Diferença (calculado - referência)",
                    ),
                ),
                ("message", models.TextField(blank=True, default="", verbose_name="Mensagem")),
                (
                    "engine_version",
                    models.CharField(
                        blank=True, default="", max_length=50, verbose_name="Versão do composition-engine"
                    ),
                ),
                ("validated_at", models.DateTimeField(default=django.utils.timezone.now, verbose_name="Validada em")),
                (
                    "composition",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="validations",
                        to="core.composition",
                        verbose_name="Composição",
                    ),
                ),
                (
                    "source_file",
                    models.ForeignKey(
                        limit_choices_to={"type_file": "SI"},
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="composition_validations",
                        to="core.sourcefile",
                        verbose_name="Sintético de composições (preços da UF)",
                    ),
                ),
            ],
            options={
                "verbose_name": "Validação de composição",
                "verbose_name_plural": "Validações de composições",
                "ordering": ["source_file", "composition"],
                "constraints": [
                    models.UniqueConstraint(fields=("composition", "source_file"), name="unique_composition_validation")
                ],
            },
        ),
    ]
