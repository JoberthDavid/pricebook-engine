import decimal
from django.db import migrations, models
import django.db.models.deletion


def seed_canteiro_catalog(apps, schema_editor):
    Container = apps.get_model("sicro", "CanteiroContainerType")
    Installation = apps.get_model("sicro", "CanteiroInstallationReference")
    values = [
        ("M0066", "Contêiner térmico, janela e banheiro — 2 TEU", "12.19", "2.44", "29.740"),
        ("M0057", "Contêiner com janela — 1 TEU duplo", "6.09", "4.88", "29.720"),
        ("M0058", "Contêiner com janela e dois banheiros — 1 TEU duplo", "6.09", "4.88", "29.720"),
        ("M0059", "Contêiner térmico, janela e banheiro — 1 TEU", "6.09", "2.44", "14.860"),
        ("M0041", "Contêiner com dois banheiros — 1 TEU", "6.09", "2.44", "14.860"),
        ("M0042", "Contêiner com janela — 1 TEU", "6.09", "2.44", "14.860"),
        ("M0071", "Contêiner para guarita — 1/2 TEU", "3.05", "2.44", "7.440"),
    ]
    containers = {}
    for code, description, length, width, area in values:
        containers[code], _ = Container.objects.update_or_create(
            code=code,
            defaults={
                "description": description,
                "length_m": decimal.Decimal(length),
                "width_m": decimal.Decimal(width),
                "unit_area_m2": decimal.Decimal(area),
            },
        )
    rows = [
        ("INST-001", "Escritório / seção técnica", "M0066"),
        ("INST-002", "Almoxarifado", "M0057"),
        ("INST-003", "Depósito", "M0057"),
        ("INST-004", "Laboratório", "M0057"),
        ("INST-005", "Refeitório / cozinha", "M0057"),
        ("INST-006", "Alojamentos", "M0059"),
        ("INST-007", "Banheiros / vestiário", "M0041"),
        ("INST-008", "Guarita", "M0071"),
    ]
    for position, (code, name, container_code) in enumerate(rows, start=1):
        Installation.objects.update_or_create(
            nature="ROAD_MAINTENANCE",
            code=code,
            defaults={
                "name": name,
                "container_type": containers[container_code],
                "position": position,
                "active": True,
            },
        )


class Migration(migrations.Migration):
    dependencies = [("sicro", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="CanteiroContainerType",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=16, unique=True)),
                ("description", models.CharField(max_length=200)),
                ("length_m", models.DecimalField(decimal_places=2, max_digits=7)),
                ("width_m", models.DecimalField(decimal_places=2, max_digits=7)),
                ("unit_area_m2", models.DecimalField(decimal_places=3, max_digits=8)),
                ("reference", models.CharField(default="SICRO V06 — Canteiro de obras", max_length=160)),
            ],
            options={"db_table": "sicro_canteiro_container_types", "ordering": ["code"]},
        ),
        migrations.CreateModel(
            name="CanteiroInstallationReference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nature", models.CharField(choices=[("ROAD_MAINTENANCE", "Conservação rodoviária")], max_length=32)),
                ("code", models.CharField(max_length=32)),
                ("name", models.CharField(max_length=160)),
                ("position", models.PositiveSmallIntegerField(default=0)),
                ("reference", models.CharField(default="SICRO V06 — Canteiro de obras", max_length=160)),
                ("active", models.BooleanField(default=True)),
                ("container_type", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="installation_references", to="sicro.canteirocontainertype")),
            ],
            options={"db_table": "sicro_canteiro_installations", "ordering": ["nature", "position", "id"]},
        ),
        migrations.AddConstraint(
            model_name="canteiroinstallationreference",
            constraint=models.UniqueConstraint(fields=("nature", "code"), name="unique_canteiro_installation_nature_code"),
        ),
        migrations.RunPython(seed_canteiro_catalog, migrations.RunPython.noop),
    ]
