from django.db import migrations, models


def copy_origin_products(apps, schema_editor):
    AsphaltOrigin = apps.get_model("anp", "AsphaltOrigin")
    database = schema_editor.connection.alias
    for origin in AsphaltOrigin.objects.using(database).all().iterator():
        product_ids = (
            origin.materials.using(database)
            .values_list("product_id", flat=True)
            .distinct()
        )
        origin.products.add(*product_ids)


class Migration(migrations.Migration):

    dependencies = [
        ("anp", "0005_origens_shapefile"),
    ]

    operations = [
        migrations.AddField(
            model_name="asphaltorigin",
            name="products",
            field=models.ManyToManyField(
                blank=True,
                help_text="Nenhum marcado: a origem fornece todos os produtos asfálticos.",
                related_name="origins",
                to="anp.asphaltproduct",
                verbose_name="Produtos ANP fornecidos",
            ),
        ),
        migrations.RunPython(copy_origin_products, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="asphaltorigin",
            name="materials",
        ),
        migrations.DeleteModel(
            name="SicroAsphaltMaterial",
        ),
    ]
