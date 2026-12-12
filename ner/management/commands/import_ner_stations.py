from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ner.models import DNIT_182_2018, PluviometricStation
from ner.stations import NORM_CSV, StationFileError, read_stations, save_stations


class Command(BaseCommand):
    help = (
        "Atualiza as estações pluviométricas do NER a partir de um CSV. Sem arquivo, "
        "usa o da DNIT 182/2018-PRO, que a migração já cadastra."
    )

    def add_arguments(self, parser):
        parser.add_argument("csv_file", nargs="?", default=str(NORM_CSV))
        parser.add_argument("--norm-reference", default=DNIT_182_2018)
        parser.add_argument(
            "--any-count", action="store_true", help="Não exige as 82 estações da DNIT 182/2018."
        )
        parser.add_argument("--dry-run", action="store_true", help="Só valida o arquivo.")

    def handle(self, *args, csv_file, norm_reference, any_count, dry_run, **options):
        try:
            records = read_stations(csv_file, expected=None if any_count else 82)
        except (StationFileError, OSError) as exc:
            raise CommandError(str(exc)) from exc

        if dry_run:
            self.stdout.write(self.style.WARNING(f"{len(records)} estações válidas; nada foi gravado."))
            return

        with transaction.atomic():
            created, updated = save_stations(PluviometricStation, records, norm_reference)

        self.stdout.write(self.style.SUCCESS(f"Estações criadas: {created}; atualizadas: {updated}."))
