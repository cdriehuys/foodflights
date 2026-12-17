import datetime
import tempfile

from django.core.management.base import BaseCommand, CommandError

from pipeline import faa, osm

STEPS = ("faa", "osm")


class Command(BaseCommand):
    help = "Rebuild the dataset from its open sources."

    def add_arguments(self, parser):
        parser.add_argument(
            "--only", choices=STEPS, help="Run only this step of the rebuild."
        )
        parser.add_argument(
            "--cycle",
            type=datetime.date.fromisoformat,
            help="FAA NASR cycle effective date (YYYY-MM-DD). Default: the current one.",
        )
        parser.add_argument(
            "--faa-zip",
            help="A downloaded NASR airport zip (*_APT_CSV.zip) to use instead.",
        )
        parser.add_argument(
            "--overture-release",
            help="Overture Maps release, e.g. 2026-12-16.0. Default: the latest.",
        )

    def handle(
        self,
        *args,
        only=None,
        cycle=None,
        faa_zip=None,
        overture_release=None,
        **options,
    ):
        steps = (only,) if only else STEPS
        if "faa" in steps:
            self.import_faa(cycle, faa_zip)
        if "osm" in steps:
            self.import_osm(overture_release)

    def import_faa(self, cycle, zip_path):
        if zip_path:
            self.stdout.write(f"FAA: loading {zip_path}")
            result = faa.load(zip_path)
        else:
            cycle = cycle or faa.current_cycle(datetime.date.today())
            self.stdout.write(f"FAA: downloading the {cycle} cycle")
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    zip_path = faa.download(cycle, tmp)
                except OSError as e:
                    raise CommandError(f"Couldn't download the FAA data: {e}") from e
                result = faa.load(zip_path)
        self.stdout.write(
            self.style.SUCCESS(
                f"FAA: {result.airports_created} airports added, "
                f"{result.airports_updated} updated, "
                f"{result.airports_deleted} removed; {result.runways} runways"
            )
        )

    def import_osm(self, release):
        self.stdout.write("OSM: reading airport boundaries and aprons from Overture")
        result = osm.load(release)
        self.stdout.write(
            self.style.SUCCESS(
                f"OSM ({result.release}): {result.with_boundary} of {result.airports} "
                f"airports have a boundary, {result.with_ramp} a ramp"
            )
        )
