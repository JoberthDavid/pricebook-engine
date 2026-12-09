"""
Um analítico por data-base e sintéticos por UF.

O analítico é a estrutura das composições, igual em todas as UFs e nos
dois sistemas (só os custos de mão de obra e equipamento mudam, e eles
não são lidos do analítico). Os sintéticos são preços e mudam por UF e
sistema. A restrição `unique_file` (sem a UF) é trocada por duas:

- unique_analytic_per_data_base: um AN por metodologia e data-base;
- unique_synthetic_per_uf: um sintético por metodologia, data-base, UF,
  sistema e tipo.

A validação das composições passa a ser ligada ao sintético de
composições (SI) da UF, de onde vem o custo de referência.

Se o banco já tiver dois analíticos do mesmo mês (onerado e desonerado,
por exemplo), a migration para com a lista deles: apague um e rode de
novo.
"""

from django.db import migrations, models


def refuse_duplicate_analytics(apps, schema_editor):
    SourceFile = apps.get_model("core", "SourceFile")
    seen, duplicates = {}, []
    for pk, methodology, data_base in SourceFile.objects.filter(type_file="AN").values_list(
        "pk", "methodology", "data_base"
    ).order_by("pk"):
        key = (methodology, data_base)
        if key in seen:
            duplicates.append(f"{methodology} {data_base:%m/%Y} (ids {seen[key]} e {pk})")
        else:
            seen[key] = pk
    if duplicates:
        raise RuntimeError(
            "Há mais de um analítico na mesma data-base; deixe um só por mês e rode o migrate de novo: "
            + "; ".join(duplicates)
        )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0006_sourcefile_cleanup_and_composition_validation"),
    ]

    operations = [
        migrations.RunPython(refuse_duplicate_analytics, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="sourcefile",
            name="unique_file",
        ),
        migrations.AddConstraint(
            model_name="sourcefile",
            constraint=models.UniqueConstraint(
                condition=models.Q(("type_file", "AN")),
                fields=("methodology", "data_base"),
                name="unique_analytic_per_data_base",
            ),
        ),
        migrations.AddConstraint(
            model_name="sourcefile",
            constraint=models.UniqueConstraint(
                condition=models.Q(("type_file", "AN"), _negated=True),
                fields=("methodology", "data_base", "uf", "type_system", "type_file"),
                name="unique_synthetic_per_uf",
            ),
        ),
        migrations.AlterField(
            model_name="compositionvalidation",
            name="source_file",
            field=models.ForeignKey(
                limit_choices_to={"type_file": "SI"},
                on_delete=models.CASCADE,
                related_name="composition_validations",
                to="core.sourcefile",
                verbose_name="Sintético de composições (preços da UF)",
            ),
        ),
    ]
