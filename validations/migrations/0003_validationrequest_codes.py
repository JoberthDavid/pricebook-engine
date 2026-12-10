"""Pedido de validação de algumas composições (vazio: todas as do mês)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("validations", "0002_validationrequest"),
    ]

    operations = [
        migrations.AddField(
            model_name="validationrequest",
            name="codes",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text="Códigos das composições a validar; vazio: todas as do analítico do mês.",
                verbose_name="Composições",
            ),
        ),
    ]
