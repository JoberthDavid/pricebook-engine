import django.core.validators
import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="AdjustmentIndex",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=200, verbose_name="Nome")),
                ("base_date", models.DateField(verbose_name="Base (mês = 100)")),
                (
                    "discontinued_after",
                    models.DateField(
                        blank=True,
                        help_text="Último mês publicado, quando o DNIT descontinuou a série.",
                        null=True,
                        verbose_name="Descontinuada após",
                    ),
                ),
                ("notes", models.TextField(blank=True, default="", verbose_name="Observações")),
            ],
            options={
                "verbose_name": "Série de índice",
                "verbose_name_plural": "Séries de índices",
                "ordering": ["base_date", "name"],
                "constraints": [models.UniqueConstraint(fields=("name", "base_date"), name="unique_index_name_base")],
            },
        ),
        migrations.CreateModel(
            name="IndexPublication",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "file",
                    models.FileField(
                        upload_to="indices/publicacoes/",
                        validators=[django.core.validators.FileExtensionValidator(["pdf"])],
                        verbose_name="Arquivo",
                    ),
                ),
                ("original_name", models.CharField(max_length=255, verbose_name="Nome do arquivo enviado")),
                ("sha256", models.CharField(max_length=64, unique=True, verbose_name="SHA-256")),
                ("uploaded_at", models.DateTimeField(default=django.utils.timezone.now, verbose_name="Enviado em")),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("NF", "Na fila"),
                            ("AN", "Em andamento"),
                            ("OK", "Gravado"),
                            ("RE", "Recusado"),
                            ("FA", "Falha"),
                            ("CA", "Cancelado"),
                        ],
                        db_index=True,
                        default="NF",
                        max_length=2,
                        verbose_name="Situação",
                    ),
                ),
                ("queued_at", models.DateTimeField(default=django.utils.timezone.now, verbose_name="Entrada na fila")),
                ("started_at", models.DateTimeField(blank=True, null=True, verbose_name="Início")),
                ("finished_at", models.DateTimeField(blank=True, null=True, verbose_name="Fim")),
                ("first_month", models.DateField(blank=True, null=True, verbose_name="Primeiro mês")),
                ("last_month", models.DateField(blank=True, null=True, verbose_name="Último mês")),
                ("values_count", models.IntegerField(default=0, verbose_name="Valores")),
                ("new_values", models.IntegerField(default=0, verbose_name="Novos")),
                ("revised_values", models.IntegerField(default=0, verbose_name="Revisados")),
                ("summary", models.TextField(blank=True, default="", verbose_name="Resumo")),
                ("issues", models.JSONField(blank=True, default=list, verbose_name="Problemas")),
            ],
            options={
                "verbose_name": "Publicação (PDF)",
                "verbose_name_plural": "Publicações (PDFs)",
                "ordering": ["-pk"],
            },
        ),
        migrations.CreateModel(
            name="AdjustmentIndexAlias",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "normalized_label",
                    models.CharField(
                        db_index=True,
                        help_text='Maiúsculas, sem acentos e sem pontuação; por exemplo "CONSULTORIA SUPERVISAO E PROJETOS".',
                        max_length=200,
                        verbose_name="Grafia normalizada",
                    ),
                ),
                (
                    "index",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="aliases",
                        to="indices.adjustmentindex",
                        verbose_name="Série",
                    ),
                ),
            ],
            options={
                "verbose_name": "Grafia",
                "verbose_name_plural": "Grafias",
                "ordering": ["normalized_label"],
                "constraints": [
                    models.UniqueConstraint(fields=("index", "normalized_label"), name="unique_index_alias")
                ],
            },
        ),
        migrations.CreateModel(
            name="AdjustmentIndexRevision",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("month", models.DateField(verbose_name="Mês")),
                ("old_value", models.DecimalField(decimal_places=3, max_digits=14, verbose_name="Valor anterior")),
                ("new_value", models.DecimalField(decimal_places=3, max_digits=14, verbose_name="Valor novo")),
                ("revised_at", models.DateTimeField(default=django.utils.timezone.now, verbose_name="Revisado em")),
                (
                    "index",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="revisions",
                        to="indices.adjustmentindex",
                        verbose_name="Série",
                    ),
                ),
                (
                    "publication",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="revisions",
                        to="indices.indexpublication",
                        verbose_name="Publicação",
                    ),
                ),
            ],
            options={
                "verbose_name": "Revisão de valor",
                "verbose_name_plural": "Revisões de valores",
                "ordering": ["-revised_at"],
            },
        ),
        migrations.CreateModel(
            name="AdjustmentIndexValue",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("month", models.DateField(verbose_name="Mês")),
                ("value", models.DecimalField(decimal_places=3, max_digits=14, verbose_name="Valor")),
                (
                    "index",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="values",
                        to="indices.adjustmentindex",
                        verbose_name="Série",
                    ),
                ),
                (
                    "publication",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="values",
                        to="indices.indexpublication",
                        verbose_name="Publicação",
                    ),
                ),
            ],
            options={
                "verbose_name": "Valor de índice",
                "verbose_name_plural": "Valores de índices",
                "ordering": ["index", "month"],
                "constraints": [models.UniqueConstraint(fields=("index", "month"), name="unique_index_month")],
            },
        ),
    ]
