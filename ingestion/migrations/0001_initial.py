"""Fila e histórico de processamento (IngestionRun e IngestionIssue)."""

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
            name="IngestionRun",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("queued_at", models.DateTimeField(default=django.utils.timezone.now, verbose_name="Entrada na fila")),
                ("started_at", models.DateTimeField(blank=True, null=True, verbose_name="Início")),
                ("finished_at", models.DateTimeField(blank=True, null=True, verbose_name="Fim")),
                (
                    "outcome",
                    models.CharField(
                        choices=[
                            ("NF", "Na fila"),
                            ("AN", "Em andamento"),
                            ("OK", "Gravado"),
                            ("PA", "Gravado com composições ignoradas"),
                            ("RE", "Recusado"),
                            ("FA", "Falha inesperada"),
                            ("CA", "Cancelado"),
                        ],
                        db_index=True,
                        default="AN",
                        max_length=2,
                        verbose_name="Resultado",
                    ),
                ),
                ("summary", models.TextField(blank=True, default="", verbose_name="Resumo")),
                ("items", models.IntegerField(default=0, verbose_name="Itens")),
                ("monetary_values", models.IntegerField(default=0, verbose_name="Valores monetários")),
                ("compositions", models.IntegerField(default=0, verbose_name="Composições gravadas")),
                ("inputs", models.IntegerField(default=0, verbose_name="Insumos gravados")),
                ("skipped_compositions", models.IntegerField(default=0, verbose_name="Composições ignoradas")),
                ("errors", models.IntegerField(default=0, verbose_name="Erros")),
                ("warnings", models.IntegerField(default=0, verbose_name="Avisos")),
                (
                    "source_file",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="ingestion_runs",
                        to="core.sourcefile",
                        verbose_name="Arquivo de origem",
                    ),
                ),
            ],
            options={
                "verbose_name": "Processamento",
                "verbose_name_plural": "Processamentos",
                "ordering": ["-pk"],
            },
        ),
        migrations.CreateModel(
            name="IngestionIssue",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "action",
                    models.CharField(
                        choices=[("RE", "Recusou o arquivo"), ("IG", "Composição ignorada"), ("AV", "Aviso")],
                        max_length=2,
                        verbose_name="Efeito",
                    ),
                ),
                (
                    "item_kind",
                    models.CharField(
                        choices=[
                            ("CO", "Composição"),
                            ("MA", "Material"),
                            ("MO", "Mão de obra"),
                            ("EQ", "Equipamento"),
                            ("AR", "Arquivo"),
                        ],
                        max_length=2,
                        verbose_name="Tipo de item",
                    ),
                ),
                ("code", models.CharField(blank=True, db_index=True, default="", max_length=20, verbose_name="Código")),
                (
                    "related_code",
                    models.CharField(blank=True, db_index=True, default="", max_length=20, verbose_name="Código citado"),
                ),
                ("location", models.CharField(blank=True, default="", max_length=100, verbose_name="Local no arquivo")),
                ("message", models.TextField(verbose_name="Problema")),
                (
                    "run",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="issues",
                        to="ingestion.ingestionrun",
                        verbose_name="Processamento",
                    ),
                ),
            ],
            options={
                "verbose_name": "Problema de processamento",
                "verbose_name_plural": "Problemas de processamento",
                "ordering": ["run", "pk"],
            },
        ),
    ]
