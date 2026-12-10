from django import forms


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": ".pdf,.zip"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            return [single(item, initial) for item in data]
        return [single(data, initial)]


class UploadIndicesForm(forms.Form):
    files = MultipleFileField(
        label="Arquivos",
        help_text="Um ou mais PDFs de índices do DNIT, ou um zip com os PDFs (de qualquer ano, em qualquer ordem).",
    )
