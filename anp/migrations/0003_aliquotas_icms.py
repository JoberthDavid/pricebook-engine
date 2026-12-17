import django.core.validators
from django.db import migrations, models

UFS = ['AC', 'AL', 'AP', 'AM', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MT', 'MS', 'MG', 'PA', 'PB', 'PR', 'PE', 'PI', 'RJ', 'RN', 'RS', 'RO', 'RR', 'SC', 'SP', 'SE', 'TO']


def create_rows(apps, schema_editor):
    IcmsRate = apps.get_model("anp", "IcmsRate")
    IcmsRate.objects.bulk_create([IcmsRate(uf=uf) for uf in UFS], ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [
        ("anp", "0002_seed"),
    ]

    operations = [
        migrations.CreateModel(
            name="IcmsRate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "uf",
                    models.CharField(
                        choices=[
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
                        ],
                        max_length=2,
                        unique=True,
                        verbose_name="UF",
                    ),
                ),
                (
                    "rate",
                    models.DecimalField(
                        blank=True,
                        decimal_places=4,
                        help_text="Percentual, por exemplo 19 ou 20,5. Vazio: ainda não informada.",
                        max_digits=7,
                        null=True,
                        validators=[
                            django.core.validators.MinValueValidator(0),
                            django.core.validators.MaxValueValidator(100),
                        ],
                        verbose_name="Alíquota (%)",
                    ),
                ),
                (
                    "notes",
                    models.CharField(blank=True, default="", max_length=255, verbose_name="Fonte / observação"),
                ),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Atualizado em")),
            ],
            options={
                "verbose_name": "Alíquota de ICMS",
                "verbose_name_plural": "Alíquotas de ICMS (materiais asfálticos)",
                "ordering": ["uf"],
            },
        ),
        # Uma linha por UF, sem alíquota: o admin só preenche.
        migrations.RunPython(create_rows, migrations.RunPython.noop),
    ]
