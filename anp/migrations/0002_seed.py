"""Os produtos asfálticos da ANP e suas grafias (anp.seed)."""

from datetime import date

from django.db import migrations


def seed(apps, schema_editor):
    from anp.seed import PRODUCTS

    Product = apps.get_model("anp", "AsphaltProduct")
    Alias = apps.get_model("anp", "AsphaltProductAlias")
    for name, last, labels in PRODUCTS:
        discontinued = date(int(last[3:]), int(last[:2]), 1) if last else None
        product, _ = Product.objects.get_or_create(name=name, defaults={"discontinued_after": discontinued})
        for label in labels:
            Alias.objects.get_or_create(normalized_label=label, defaults={"product": product})

def unseed(apps, schema_editor):
    apps.get_model("anp", "AsphaltProduct").objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [("anp", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
