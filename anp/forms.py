"""Formulários do admin da ANP: importação das origens por shapefile (UC18)."""

from django import forms

from .models import AsphaltOrigin
from .shapefile_import import TARGETS


class ShapefileUploadForm(forms.Form):
    file = forms.FileField(
        label='Arquivo .zip',
        help_text='Shapefile de pontos: .shp, .shx e .dbf, de preferência com .prj e .cpg/.cst.',
        widget=forms.ClearableFileInput(attrs={'accept': '.zip'}),
    )

    def clean_file(self):
        file = self.cleaned_data['file']
        if not file.name.lower().endswith('.zip'):
            raise forms.ValidationError('Envie um arquivo .zip.')
        return file


class ShapefileMappingForm(forms.Form):
    kind = forms.ChoiceField(label='Tipo das origens deste arquivo', choices=AsphaltOrigin.KINDS)
    title_case = forms.BooleanField(
        label='Nome e município em maiúsculas viram "Nome Próprio"', required=False, initial=True
    )
    deactivate_missing = forms.BooleanField(
        label='Desativar as origens deste tipo importadas antes e que não estão neste arquivo',
        required=False,
        initial=False,
    )

    def __init__(self, *args, fields: list[str], **kwargs):
        super().__init__(*args, **kwargs)
        choices = [('', '— nenhuma —')] + [(name, name) for name in fields]
        for target, (label, _) in TARGETS.items():
            required = target in ('name', 'municipality', 'uf')
            self.fields[f'col_{target}'] = forms.ChoiceField(
                label=f'Coluna de {label.lower() if target != "uf" else "UF"}',
                choices=choices,
                required=required,
            )

    def mapping(self) -> dict[str, str]:
        return {target: self.cleaned_data.get(f'col_{target}', '') for target in TARGETS}
