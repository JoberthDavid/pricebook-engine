"""Formulário "Validar data-base" do admin."""

from __future__ import annotations

from datetime import date

from django import forms

from sicro.usefuls.choices import METHODOLOGY, NAO_APLICAVEL, TYPE_SYSTEM, UF


class MonthField(forms.CharField):
    """Mês no formato MM/AAAA; devolve o primeiro dia do mês."""

    def to_python(self, value):
        value = super().to_python(value).strip()
        if not value:
            return None
        try:
            month, year = value.split("/")
            return date(int(year), int(month), 1)
        except (ValueError, TypeError):
            raise forms.ValidationError("Informe o mês no formato MM/AAAA, por exemplo 07/2023.") from None


class ValidateDataBaseForm(forms.Form):
    methodology = forms.ChoiceField(label="Metodologia", choices=METHODOLOGY, initial="SC")
    data_base = MonthField(label="Data-base", help_text="MM/AAAA, por exemplo 07/2023.")
    uf = forms.ChoiceField(label="UF", choices=[("", "Todas as UFs")] + list(UF), required=False)
    type_system = forms.ChoiceField(
        label="Sistema",
        choices=[("", "Todos os sistemas")] + [(c, label) for c, label in TYPE_SYSTEM if c != NAO_APLICAVEL],
        required=False,
    )
