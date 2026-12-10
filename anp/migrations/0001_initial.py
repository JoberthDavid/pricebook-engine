import django.core.validators
import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models

SCOPES = [("UF", "UF"), ("RG", "Região")]


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="AsphaltProduct",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=200, unique=True, verbose_name="Nome")),
                (
                    "discontinued_after",
                    models.DateField(
                        blank=True,
                        help_text="Último mês publicado, quando a ANP deixou de publicar o produto.",
                        null=True,
                        verbose_name="Descontinuado após",
                    ),
                ),
                ("notes", models.TextField(blank=True, default="", verbose_name="Observações")),
            ],
            options={
                "verbose_name": "Produto asfáltico",
                "verbose_name_plural": "Produtos asfálticos",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="PricePublication",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "file",
                    models.FileField(
                        upload_to="anp/publicacoes/",
                        validators=[django.core.validators.FileExtensionValidator(["xlsx", "xls"])],
                        verbose_name="Arquivo",
                    ),
                ),
                ("original_name", models.CharField(max_length=255, verbose_name="Nome do arquivo enviado")),
                ("sha256", models.CharField(max_length=64, unique=True, verbose_name="SHA-256")),
                ("uploaded_at", models.DateTimeField(default=django.utils.timezone.now, verbose_name="Enviado em")),
                (
                    "scope",
                    models.CharField(blank=True, choices=SCOPES, default="", max_length=2, verbose_name="Abrangência"),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("NF", "Na fila"),
                            ("AN", "Em andamento"),
                            ("OK", "Gravado"),
                            ("RE", "Recusado"),
                            ("FA", "Falha"),
                            ("CA", "Cancelado"),
                        ],
                        db_index=True,
                        default="NF",
                        max_length=2,
                        verbose_name="Situação",
                    ),
                ),
                ("queued_at", models.DateTimeField(default=django.utils.timezone.now, verbose_name="Entrada na fila")),
                ("started_at", models.DateTimeField(blank=True, null=True, verbose_name="Início")),
                ("finished_at", models.DateTimeField(blank=True, null=True, verbose_name="Fim")),
                ("first_month", models.DateField(blank=True, null=True, verbose_name="Primeiro mês")),
                ("last_month", models.DateField(blank=True, null=True, verbose_name="Último mês")),
                ("values_count", models.IntegerField(default=0, verbose_name="Preços")),
                ("missing_count", models.IntegerField(default=0, verbose_name="Sem preço")),
                ("new_values", models.IntegerField(default=0, verbose_name="Novos")),
                ("revised_values", models.IntegerField(default=0, verbose_name="Revisados")),
                ("summary", models.TextField(blank=True, default="", verbose_name="Resumo")),
                ("issues", models.JSONField(blank=True, default=list, verbose_name="Problemas")),
            ],
            options={
                "verbose_name": "Publicação (planilha)",
                "verbose_name_plural": "Publicações (planilhas)",
                "ordering": ["-pk"],
            },
        ),
        migrations.CreateModel(
            name="AsphaltProductAlias",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "normalized_label",
                    models.CharField(
                        help_text='Maiúsculas, sem acentos e sem pontuação; por exemplo "CIMENTOS ASFALTICOS CAP 50 70".',
                        max_length=200,
                        unique=True,
                        verbose_name="Grafia normalizada",
                    ),
                ),
                (
                    "product",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="aliases",
                        to="anp.asphaltproduct",
                        verbose_name="Produto",
                    ),
                ),
            ],
            options={
                "verbose_name": "Grafia",
                "verbose_name_plural": "Grafias",
                "ordering": ["normalized_label"],
            },
        ),
        migrations.CreateModel(
            name="SicroAsphaltMaterial",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sicro_code", models.CharField(max_length=20, unique=True, verbose_name="Código SICRO")),
                ("sicro_description", models.CharField(max_length=255, verbose_name="Descrição SICRO")),
                (
                    "sicro_unit",
                    models.CharField(
                        default="t",
                        help_text='O preço da ANP é em R$/kg; para a unidade "t" ele é multiplicado por 1.000.',
                        max_length=10,
                        verbose_name="Unidade SICRO",
                    ),
                ),
                (
                    "product",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="sicro_materials",
                        to="anp.asphaltproduct",
                        verbose_name="Produto ANP",
                    ),
                ),
            ],
            options={
                "verbose_name": "Material SICRO",
                "verbose_name_plural": "Materiais SICRO ↔ produtos ANP",
                "ordering": ["sicro_code"],
            },
        ),
        migrations.CreateModel(
            name="AsphaltPriceRevision",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("scope", models.CharField(choices=SCOPES, max_length=2, verbose_name="Abrangência")),
                ("locality", models.CharField(max_length=2, verbose_name="Local")),
                ("month", models.DateField(verbose_name="Mês")),
                ("old_price", models.DecimalField(decimal_places=6, max_digits=12, verbose_name="Preço anterior")),
                ("new_price", models.DecimalField(decimal_places=6, max_digits=12, verbose_name="Preço novo")),
                ("revised_at", models.DateTimeField(default=django.utils.timezone.now, verbose_name="Revisado em")),
                (
                    "product",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="revisions",
                        to="anp.asphaltproduct",
                        verbose_name="Produto",
                    ),
                ),
                (
                    "publication",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="revisions",
                        to="anp.pricepublication",
                        verbose_name="Publicação",
                    ),
                ),
            ],
            options={
                "verbose_name": "Revisão de preço",
                "verbose_name_plural": "Revisões de preços",
                "ordering": ["-revised_at"],
            },
        ),
        migrations.CreateModel(
            name="AsphaltPrice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("scope", models.CharField(choices=SCOPES, max_length=2, verbose_name="Abrangência")),
                (
                    "locality",
                    models.CharField(
                        help_text="Sigla da UF, ou da região: N, NE, CO, SE, S e BR (Brasil).",
                        max_length=2,
                        verbose_name="Local",
                    ),
                ),
                ("month", models.DateField(verbose_name="Mês")),
                ("price", models.DecimalField(decimal_places=6, max_digits=12, verbose_name="Preço (R$/kg)")),
                (
                    "product",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="prices",
                        to="anp.asphaltproduct",
                        verbose_name="Produto",
                    ),
                ),
                (
                    "publication",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="prices",
                        to="anp.pricepublication",
                        verbose_name="Publicação",
                    ),
                ),
            ],
            options={
                "verbose_name": "Preço",
                "verbose_name_plural": "Preços",
                "ordering": ["product", "scope", "locality", "month"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("product", "scope", "locality", "month"), name="unique_asphalt_price"
                    )
                ],
            },
        ),
    ]
