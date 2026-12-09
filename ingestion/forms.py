"""Formulário "Enviar data-base" do admin (fase 9b)."""

from __future__ import annotations

import re
from datetime import date

from django import forms

from structures.choices import METHODOLOGY, SICRO, UF

# A lista UF dos models tem o rótulo do Acre trocado ('AMAZONAS'); corrigir
# lá exigiria migration. No formulário, o rótulo certo.
UF_CHOICES = [(code, "ACRE" if code == "AC" else label) for code, label in UF]

_MONTH = re.compile(r"^\s*(?:(\d{4})-(\d{1,2})|(\d{1,2})/(\d{4}))\s*$")


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            return [single(item, initial) for item in data]
        return [single(data, initial)]


class DataBaseUploadForm(forms.Form):
    methodology = forms.ChoiceField(label="Metodologia", choices=METHODOLOGY, initial=SICRO)
    uf = forms.ChoiceField(label="UF", choices=UF_CHOICES)
    data_base = forms.CharField(
        label="Data-base",
        help_text="Mês e ano, como 07/2023.",
        widget=forms.TextInput(attrs={"placeholder": "MM/AAAA"}),
    )
    files = MultipleFileField(
        label="Arquivos",
        help_text=(
            "Todos os relatórios da data-base de uma vez. O tipo e o sistema (com ou sem "
            "desoneração) são lidos do conteúdo. Encargos Sociais e Origem de Preços podem "
            "ir junto: são ignorados."
        ),
    )

    def clean_data_base(self) -> date:
        match = _MONTH.match(self.cleaned_data["data_base"])
        if not match:
            raise forms.ValidationError("Use o formato MM/AAAA, por exemplo 07/2023.")
        year, month = (match.group(1), match.group(2)) if match.group(1) else (match.group(4), match.group(3))
        try:
            return date(int(year), int(month), 1)
        except ValueError:
            raise forms.ValidationError("Mês inválido.") from None
