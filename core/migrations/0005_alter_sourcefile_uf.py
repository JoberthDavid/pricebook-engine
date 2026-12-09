"""
Corrige o rótulo do Acre na lista de UFs: o original mostrava 'AMAZONAS'
para o código 'AC'. Só o rótulo muda; o valor gravado ('AC') e o banco
não mudam (o Django não gera SQL para uma mudança de choices).
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_ingestion_queue"),
    ]

    operations = [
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
                default="GO",
                max_length=2,
                verbose_name="UF",
            ),
        ),
    ]
