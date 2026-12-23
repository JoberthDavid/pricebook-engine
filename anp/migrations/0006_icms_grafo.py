"""ICMS por par de UFs (grafo origem → destino) no lugar da alíquota por UF."""

import django.core.validators
from django.db import migrations, models

from anp.icms_reference import NOTE, reference_edges
from structures.choices import UF


def create_edges(apps, schema_editor):
    IcmsRate = apps.get_model('anp', 'IcmsRate')
    IcmsRate.objects.bulk_create(
        [IcmsRate(origin_uf=origin, destination_uf=destination, rate=rate, notes=NOTE)
         for origin, destination, rate in reference_edges()],
        ignore_conflicts=True,
    )


class Migration(migrations.Migration):
    dependencies = [
        ('anp', '0005_origens_shapefile'),
    ]

    operations = [
        migrations.DeleteModel(name='IcmsRate'),
        migrations.CreateModel(
            name='IcmsRate',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('origin_uf', models.CharField(choices=UF, max_length=2, verbose_name='UF de origem')),
                ('destination_uf', models.CharField(choices=UF, max_length=2, verbose_name='UF de destino')),
                (
                    'rate',
                    models.DecimalField(
                        blank=True,
                        decimal_places=4,
                        help_text='Percentual, por exemplo 12 ou 20,5. Vazio: ainda não informada.',
                        max_digits=7,
                        null=True,
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(100),
                        ],
                        verbose_name='Alíquota (%)',
                    ),
                ),
                ('notes', models.CharField(blank=True, default='', max_length=255, verbose_name='Fonte / observação')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='Atualizado em')),
            ],
            options={
                'verbose_name': 'Alíquota de ICMS (origem → destino)',
                'verbose_name_plural': 'Alíquotas de ICMS (grafo origem → destino)',
                'ordering': ['origin_uf', 'destination_uf'],
                'constraints': [
                    models.UniqueConstraint(fields=('origin_uf', 'destination_uf'), name='anp_icms_unique_route'),
                ],
            },
        ),
        migrations.RunPython(create_edges, migrations.RunPython.noop),
    ]
