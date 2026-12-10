"""
SourceFile:

- remove `number_of_lines_to_skip` (usado só pelo pandas);
- UF e tipo de arquivo sem valor padrão (antes GOIAS e None); rótulo do
  Acre corrigido (o original mostrava 'AMAZONAS');
- novos `original_name`, `sha256`, `file_format` e `uploaded_at`,
  preenchidos no envio;
- `unique_file` (sem a UF) vira duas restrições: um analítico por mês
  (a estrutura é igual em todas as UFs e nos dois sistemas) e um
  sintético por mês, UF, sistema e tipo.

A fila e o histórico de processamento ficam no app ingestion, e a
validação das composições, no app validations, cada um com as suas
migrations.
"""

import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0002_sourcefile_accepts_pdf"),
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
        migrations.RemoveConstraint(
            model_name="sourcefile",
            name="unique_file",
        ),
        migrations.AddConstraint(
            model_name="sourcefile",
            constraint=models.UniqueConstraint(
                condition=models.Q(("type_file", "AN")),
                fields=("methodology", "data_base"),
                name="unique_analytic_per_data_base",
            ),
        ),
        migrations.AddConstraint(
            model_name="sourcefile",
            constraint=models.UniqueConstraint(
                condition=models.Q(("type_file", "AN"), _negated=True),
                fields=("methodology", "data_base", "uf", "type_system", "type_file"),
                name="unique_synthetic_per_uf",
            ),
        ),
    ]
