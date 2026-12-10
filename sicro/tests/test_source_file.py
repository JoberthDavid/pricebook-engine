from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from core import files
from core.models import File
from sicro.models import SourceFile
from sicro.usefuls.choices import ANALITICO, GOIAS, ONERADO, SICRO

MEMORY = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


def create_source_file(
    *,
    data_base=date(2023, 7, 1),
    methodology=SICRO,
    uf=GOIAS,
    type_system=ONERADO,
    type_file=ANALITICO,
    status=False,
    upload=None,
):
    return SourceFile.objects.create(
        data_base=data_base,
        methodology=methodology,
        uf=uf,
        type_system=type_system,
        type_file=type_file,
        status=status,
        upload=upload,
    )


class SourceFileTests(TestCase):
    """Persistência, valores padrão e restrições do SourceFile."""

    def test_create_source_file(self):
        source_file = create_source_file()
        self.assertIsNotNone(source_file.pk)
        self.assertEqual((source_file.methodology, source_file.uf), (SICRO, GOIAS))
        self.assertFalse(source_file.status)
        # Sem arquivo (fixtures da API): os dados do arquivo ficam vazios.
        self.assertEqual((source_file.original_name, source_file.sha256, source_file.uploaded_at), ("", "", None))

    @override_settings(STORAGES=MEMORY)
    def test_file_lives_in_core(self):
        stored = files.store("sicro", "pasta/SI.xlsx", b"PK\x03\x04conteudo")
        source_file = create_source_file(upload=stored.file)
        source_file.refresh_from_db()

        self.assertEqual(source_file.original_name, "SI.xlsx")
        self.assertEqual(source_file.file_format, "xlsx")
        self.assertEqual(len(source_file.sha256), 64)
        self.assertEqual(files.read(source_file.upload), b"PK\x03\x04conteudo")

    @override_settings(STORAGES=MEMORY)
    def test_deleting_the_source_file_deletes_the_file(self):
        stored = files.store("sicro", "SI.xlsx", b"conteudo")
        create_source_file(upload=stored.file).delete()

        self.assertFalse(File.objects.exists())
        self.assertTrue(files.store("sicro", "SI.xlsx", b"conteudo").ok)  # pode ser reenviado

    def test_duplicate_unique_combination_is_rejected(self):
        create_source_file()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                create_source_file()

    def test_empty_date_base_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                create_source_file(data_base=None)

    def test_empty_file_type_is_rejected(self):
        source_file = create_source_file(type_file="")
        with self.assertRaises(ValidationError):
            source_file.full_clean()
