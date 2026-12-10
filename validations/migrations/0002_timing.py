"""Tempo de cálculo dos pedidos de validação e de cada composição."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("validations", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="validationrequest",
            name="elapsed_seconds",
            field=models.FloatField(
                default=0,
                help_text="Soma do tempo das chamadas ao composition-engine, em segundos (também entre pausas do worker).",
                verbose_name="Tempo de cálculo (s)",
            ),
        ),
        migrations.AddField(
            model_name="compositionvalidation",
            name="duration",
            field=models.FloatField(
                blank=True,
                help_text="Tempo da chamada ao composition-engine, pelo manifold-api, em segundos.",
                null=True,
                verbose_name="Tempo (s)",
            ),
        ),
    ]
