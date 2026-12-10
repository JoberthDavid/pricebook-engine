"""As 33 séries dos índices de obras rodoviárias do DNIT e as grafias de cada uma (indices.seed)."""

from datetime import date

from django.db import migrations


def seed(apps, schema_editor):
    from indices.seed import SERIES, month

    Index = apps.get_model("indices", "AdjustmentIndex")
    Alias = apps.get_model("indices", "AdjustmentIndexAlias")
    for name, base, last, labels in SERIES:
        last = month(last)
        index, _ = Index.objects.get_or_create(
            name=name,
            base_date=date(*month(base), 1),
            defaults={"discontinued_after": date(*last, 1) if last else None},
        )
        for label in labels:
            Alias.objects.get_or_create(index=index, normalized_label=label)


def unseed(apps, schema_editor):
    apps.get_model("indices", "AdjustmentIndex").objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [("indices", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
