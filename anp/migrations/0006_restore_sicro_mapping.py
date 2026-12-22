from django.db import migrations, models
import django.db.models.deletion


def seed_sicro_materials(apps, schema_editor):
    from anp.seed import SICRO

    Product = apps.get_model("anp", "AsphaltProduct")
    Material = apps.get_model("anp", "SicroAsphaltMaterial")
    db = schema_editor.connection.alias

    for code, description, unit, product_name in SICRO:
        product = Product.objects.using(db).filter(name=product_name).first()
        if product is None:
            continue
        Material.objects.using(db).update_or_create(
            sicro_code=code,
            defaults={
                "product_id": product.pk,
                "sicro_description": description,
                "sicro_unit": unit,
            },
        )


class Migration(migrations.Migration):
    dependencies = [("anp", "0005_origens_shapefile")]

    operations = [
        migrations.CreateModel(
            name="SicroAsphaltMaterial",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sicro_code", models.CharField(max_length=20, unique=True, verbose_name="Código SICRO")),
                ("sicro_description", models.CharField(max_length=255, verbose_name="Descrição SICRO")),
                ("sicro_unit", models.CharField(default="t", help_text='O preço da ANP é em R$/kg; para a unidade "t" ele é multiplicado por 1.000.', max_length=10, verbose_name="Unidade SICRO")),
                ("product", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="sicro_materials", to="anp.asphaltproduct", verbose_name="Produto ANP")),
            ],
            options={"verbose_name": "Material SICRO", "verbose_name_plural": "Materiais SICRO ↔ produtos ANP", "ordering": ["sicro_code"]},
        ),
        migrations.AddField(
            model_name="asphaltorigin",
            name="materials",
            field=models.ManyToManyField(blank=True, help_text="Nenhum marcado: a origem fornece todos os materiais asfálticos.", related_name="origins", to="anp.sicroasphaltmaterial", verbose_name="Materiais SICRO fornecidos"),
        ),
        migrations.RunPython(seed_sicro_materials, migrations.RunPython.noop),
    ]
