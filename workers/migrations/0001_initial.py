"""Sinal de vida dos workers (tela "Filas de processamento" do admin)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="WorkerHeartbeat",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("worker_id", models.CharField(max_length=200, unique=True, verbose_name="Worker")),
                ("hostname", models.CharField(max_length=200, verbose_name="Máquina")),
                ("pid", models.IntegerField(verbose_name="Processo")),
                ("backend", models.CharField(max_length=100, verbose_name="Backend")),
                ("started_at", models.DateTimeField(verbose_name="Iniciado em")),
                ("last_seen", models.DateTimeField(db_index=True, verbose_name="Último sinal")),
            ],
            options={
                "verbose_name": "Fila de processamento",
                "verbose_name_plural": "Filas de processamento",
                "ordering": ["-last_seen"],
            },
        ),
    ]
