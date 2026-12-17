from django.db import migrations, models

UF_CHOICES = [
    ('AC', 'ACRE'),
    ('AL', 'ALAGOAS'),
    ('AP', 'AMAPÁ'),
    ('AM', 'AMAZONAS'),
    ('BA', 'BAHIA'),
    ('CE', 'CEARÁ'),
    ('DF', 'DISTRITO FEDERAL'),
    ('ES', 'ESPÍRITO SANTO'),
    ('GO', 'GOIÁS'),
    ('MA', 'MARANHÃO'),
    ('MT', 'MATO GROSSO'),
    ('MS', 'MATO GROSSO DO SUL'),
    ('MG', 'MINAS GERAIS'),
    ('PA', 'PARÁ'),
    ('PB', 'PARAÍBA'),
    ('PR', 'PARANÁ'),
    ('PE', 'PERNAMBUCO'),
    ('PI', 'PIAUÍ'),
    ('RJ', 'RIO DE JANEIRO'),
    ('RN', 'RIO GRANDE DO NORTE'),
    ('RS', 'RIO GRANDE DO SUL'),
    ('RO', 'RONDÔNIA'),
    ('RR', 'RORAIMA'),
    ('SC', 'SANTA CATARINA'),
    ('SP', 'SÃO PAULO'),
    ('SE', 'SERGIPE'),
    ('TO', 'TOCANTINS'),
]


class Migration(migrations.Migration):

    dependencies = [
        ('anp', '0003_aliquotas_icms'),
    ]

    operations = [
        migrations.CreateModel(
            name='AsphaltOrigin',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=200, verbose_name='Nome')),
                ('municipality', models.CharField(max_length=120, verbose_name='Município')),
                ('uf', models.CharField(choices=UF_CHOICES, max_length=2, verbose_name='UF')),
                ('active', models.BooleanField(default=True, verbose_name='Ativa')),
                ('notes', models.TextField(blank=True, default='', verbose_name='Observações')),
                (
                    'materials',
                    models.ManyToManyField(
                        blank=True,
                        help_text='Nenhum marcado: a origem fornece todos os materiais asfálticos.',
                        related_name='origins',
                        to='anp.sicroasphaltmaterial',
                        verbose_name='Materiais SICRO fornecidos',
                    ),
                ),
            ],
            options={
                'verbose_name': 'Origem (refinaria ou distribuidora)',
                'verbose_name_plural': 'Origens (refinarias e distribuidoras)',
                'ordering': ['uf', 'municipality', 'name'],
            },
        ),
    ]
