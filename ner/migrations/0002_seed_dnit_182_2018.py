"""As 82 estações pluviométricas da DNIT 182/2018-PRO (ner/data)."""

from django.db import migrations


def seed(apps, schema_editor):
    from ner.models import DNIT_182_2018
    from ner.stations import read_stations, save_stations

    save_stations(apps.get_model("ner", "PluviometricStation"), read_stations(), DNIT_182_2018)


def unseed(apps, schema_editor):
    apps.get_model("ner", "PluviometricStation").objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [("ner", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
