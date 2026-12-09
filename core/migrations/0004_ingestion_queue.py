"""
Fila de processamento no banco: o IngestionRun passa a nascer "na fila"
(substitui o Celery e o Redis). Novo campo `queued_at`; `started_at`
passa a ser preenchido quando o worker começa o processamento; novos
resultados "Na fila" e "Cancelado"; índice no resultado (o worker
consulta a fila por ele). Só as tabelas do histórico mudam.
"""

import django.utils.timezone
from django.db import migrations, models


def copy_started_to_queued(apps, schema_editor):
    IngestionRun = apps.get_model("core", "IngestionRun")
    IngestionRun.objects.filter(started_at__isnull=False).update(queued_at=models.F("started_at"))


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0003_ingestion_history"),
    ]

    operations = [
        migrations.AddField(
            model_name="ingestionrun",
            name="queued_at",
            field=models.DateTimeField(default=django.utils.timezone.now, verbose_name="Entrada na fila"),
        ),
        migrations.AlterField(
            model_name="ingestionrun",
            name="started_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="Início"),
        ),
        migrations.AlterField(
            model_name="ingestionrun",
            name="outcome",
            field=models.CharField(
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
        migrations.RunPython(copy_started_to_queued, migrations.RunPython.noop),
    ]
