"""
Aceita .pdf no arquivo de origem, além de .xlsx: anos em que o DNIT só
publicou o SICRO em PDF. Muda só o validador do campo; nenhuma tabela
nem coluna muda no banco.
"""

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="sourcefile",
            name="source_file",
            field=models.FileField(
                upload_to="core/file_uploaded/",
                validators=[django.core.validators.FileExtensionValidator(["xlsx", "pdf"])],
                verbose_name="Arquivo de origem",
            ),
        ),
    ]
