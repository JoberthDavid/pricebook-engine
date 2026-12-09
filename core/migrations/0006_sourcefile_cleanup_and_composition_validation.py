"""
SourceFile: remove `number_of_lines_to_skip` (usado só pelo pandas), UF e
tipo de arquivo deixam de ter valor padrão (GOIAS e None), e entram
`original_name`, `sha256`, `file_format` e `uploaded_at`. Para os
arquivos já existentes, o nome e o formato vêm do caminho gravado; o
SHA-256 fica vazio (calcular exigiria baixar cada arquivo do S3).

CompositionValidation: resultado da validação de cada composição, por
analítico, gravado pelo composition-engine.
"""

import posixpath

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


def fill_name_and_format(apps, schema_editor):
    SourceFile = apps.get_model("core", "SourceFile")
    for source_file in SourceFile.objects.all().only("pk", "source_file"):
        name = posixpath.basename(str(source_file.source_file))
        extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        SourceFile.objects.filter(pk=source_file.pk).update(
            original_name=name[:255],
            file_format=extension if extension in ("xlsx", "pdf") else "",
        )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0005_alter_sourcefile_uf"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="sourcefile",
            name="number_of_lines_to_skip",
        ),
        migrations.AlterField(
            model_name="sourcefile",
            name="uf",
            field=models.CharField(
                choices=[
                    ("AC", "ACRE"),
                    ("AL", "ALAGOAS"),
                    ("AP", "AMAPÁ"),
                    ("AM", "AMAZONAS"),
                    ("BA", "BAHIA"),
                    ("CE", "CEARÁ"),
                    ("DF", "DISTRITO FEDERAL"),
                    ("ES", "ESPÍRITO SANTO"),
                    ("GO", "GOIÁS"),
                    ("MA", "MARANHÃO"),
                    ("MT", "MATO GROSSO"),
                    ("MS", "MATO GROSSO DO SUL"),
                    ("MG", "MINAS GERAIS"),
                    ("PA", "PARÁ"),
                    ("PB", "PARAÍBA"),
                    ("PR", "PARANÁ"),
                    ("PE", "PERNAMBUCO"),
                    ("PI", "PIAUÍ"),
                    ("RJ", "RIO DE JANEIRO"),
                    ("RN", "RIO GRANDE DO NORTE"),
                    ("RS", "RIO GRANDE DO SUL"),
                    ("RO", "RONDÔNIA"),
                    ("RR", "RORAIMA"),
                    ("SC", "SANTA CATARINA"),
                    ("SP", "SÃO PAULO"),
                    ("SE", "SERGIPE"),
                    ("TO", "TOCANTINS"),
                ],
                max_length=2,
                verbose_name="UF",
            ),
        ),
        migrations.AlterField(
            model_name="sourcefile",
            name="type_file",
            field=models.CharField(
                choices=[
                    ("AN", "ANALÍTICO"),
                    ("SI", "SINTÉTICO"),
                    ("EQ", "EQUIPAMENTO"),
                    ("MO", "MÃO DE OBRA"),
                    ("MA", "MATERIAL"),
                ],
                max_length=2,
                verbose_name="Tipo de arquivo",
            ),
        ),
        migrations.AddField(
            model_name="sourcefile",
            name="original_name",
            field=models.CharField(blank=True, default="", max_length=255, verbose_name="Nome do arquivo enviado"),
        ),
        migrations.AddField(
            model_name="sourcefile",
            name="sha256",
            field=models.CharField(
                blank=True,
                db_index=True,
                default="",
                help_text="Impressão digital do conteúdo: identifica o arquivo exato e impede reenviar um idêntico.",
                max_length=64,
                verbose_name="SHA-256 do conteúdo",
            ),
        ),
        migrations.AddField(
            model_name="sourcefile",
            name="file_format",
            field=models.CharField(
                blank=True,
                choices=[("xlsx", "xlsx"), ("pdf", "PDF")],
                default="",
                max_length=4,
                verbose_name="Formato",
            ),
        ),
        migrations.AddField(
            model_name="sourcefile",
            name="uploaded_at",
            field=models.DateTimeField(default=django.utils.timezone.now, verbose_name="Enviado em"),
        ),
        migrations.RunPython(fill_name_and_format, migrations.RunPython.noop),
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
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="composition_validations",
                        to="core.sourcefile",
                        verbose_name="Analítico",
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
