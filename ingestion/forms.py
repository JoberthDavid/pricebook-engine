"""Formulário "Enviar data-base" do admin (fase 9b)."""

from __future__ import annotations

import re
from datetime import date

from django import forms

from core.models import SourceFile

from structures.choices import METHODOLOGY, SICRO, UF

UF_CHOICES = UF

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


class SourceFileAdminForm(forms.ModelForm):
    """
    Cadastro de um arquivo só, pelo admin. Ao receber um arquivo novo,
    calcula nome original, SHA-256 e formato (upload.describe) e recusa
    conteúdo idêntico ao de outro arquivo já enviado.
    """

    class Meta:
        model = SourceFile
        exclude = ["original_name", "sha256", "file_format", "uploaded_at"]

    def clean_source_file(self):
        from ingestion import upload

        uploaded = self.cleaned_data.get("source_file")
        self.details = {}
        if uploaded is None or "source_file" not in self.changed_data:
            return uploaded
        uploaded.seek(0)
        content = uploaded.read()
        uploaded.seek(0)
        details = upload.describe(content, uploaded.name)
        existing = upload.identical_to(details["sha256"], exclude_pk=self.instance.pk)
        if existing is not None:
            raise forms.ValidationError(f"Conteúdo idêntico ao de {existing}, já enviado.")
        self.details = details
        return uploaded
