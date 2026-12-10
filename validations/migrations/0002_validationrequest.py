"""Pedido de validação (a fila do trabalho) e o vínculo de cada resultado com o pedido."""

from decimal import Decimal

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0003_sourcefile_refactor"),
        ("validations", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="ValidationRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("NF", "Na fila"),
                            ("AN", "Em andamento"),
                            ("OK", "Concluído"),
                            ("FA", "Falha"),
                            ("CA", "Cancelado"),
                        ],
                        db_index=True,
                        default="NF",
                        max_length=2,
                        verbose_name="Situação",
                    ),
                ),
                (
                    "tolerance",
                    models.DecimalField(
                        decimal_places=5,
                        default=Decimal("0.02"),
                        help_text="Diferença máxima, em valor absoluto, para a composição contar como validada.",
                        max_digits=10,
                        verbose_name="Tolerância (R$)",
                    ),
                ),
                ("queued_at", models.DateTimeField(default=django.utils.timezone.now, verbose_name="Entrada na fila")),
                ("started_at", models.DateTimeField(blank=True, null=True, verbose_name="Início")),
                ("finished_at", models.DateTimeField(blank=True, null=True, verbose_name="Fim")),
                ("total", models.IntegerField(default=0, verbose_name="Composições")),
                ("processed", models.IntegerField(default=0, verbose_name="Processadas")),
                ("validated", models.IntegerField(default=0, verbose_name="Validadas")),
                ("divergent", models.IntegerField(default=0, verbose_name="Divergentes")),
                ("failed", models.IntegerField(default=0, verbose_name="Com erro")),
                ("summary", models.TextField(blank=True, default="", verbose_name="Resumo")),
                (
                    "source_file",
                    models.ForeignKey(
                        limit_choices_to={"type_file": "SI"},
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="validation_requests",
                        to="core.sourcefile",
                        verbose_name="Sintético de composições (preços da UF)",
                    ),
                ),
            ],
            options={
                "verbose_name": "Pedido de validação",
                "verbose_name_plural": "Pedidos de validação",
                "ordering": ["-pk"],
            },
        ),
        migrations.AddField(
            model_name="compositionvalidation",
            name="request",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="results",
                to="validations.validationrequest",
                verbose_name="Pedido",
            ),
        ),
    ]
