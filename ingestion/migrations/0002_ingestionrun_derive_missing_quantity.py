from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ingestion", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="ingestionrun",
            name="derive_missing_quantity",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Analítico em PDF: a linha de insumo sem quantidade (fora equipamentos) tem a quantidade "
                    "calculada por custo total ÷ custo unitário da linha."
                ),
                verbose_name="Quantidade em branco pelo custo da linha",
            ),
        ),
    ]
