import datetime
import tempfile

from django.core.management.base import BaseCommand, CommandError

from pipeline import classify, corrections, faa, osm, places
from pipeline.progress import Reporter

STEPS = ("faa", "osm", "places", "classify", "corrections")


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
        self.progress = Reporter(self.write_progress)
        steps = (only,) if only else STEPS
        if "faa" in steps:
            self.import_faa(cycle, faa_zip)
        if "osm" in steps:
            self.import_osm(overture_release)
        if "places" in steps:
            self.import_places(overture_release)
        if "classify" in steps:
            self.classify_places()
        if "corrections" in steps:
            self.apply_corrections()

    def write_progress(self, line):
        # Flushed so progress shows up when output goes to a log rather than a terminal
        self.stdout.write(line)
        self.stdout.flush()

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
        result = osm.load(release, progress=self.progress)
        self.stdout.write(
            self.style.SUCCESS(
                f"OSM ({result.release}): {result.with_boundary} of {result.airports} "
                f"airports have a boundary, {result.with_ramp} a ramp"
            )
        )

    def import_places(self, release):
        try:
            result = places.load(release, progress=self.progress)
        except places.OverpassError as e:
            raise CommandError(f"Couldn't read OSM places: {e}") from e
        self.stdout.write(
            self.style.SUCCESS(
                f"Places ({result.release}): {result.places:,} near airports "
                f"({result.created:,} added, {result.updated:,} updated, "
                f"{result.deleted:,} removed). Read {result.overture:,} from Overture and "
                f"{result.osm:,} from OSM; {result.merged:,} in both; dropped "
                f"{result.dropped_low_confidence:,} low-confidence and "
                f"{result.out_of_range:,} out of range"
            )
        )

    def classify_places(self):
        result = classify.classify(progress=self.progress)
        self.stdout.write(
            self.style.SUCCESS(
                f"Classify: {result.on_field:,} on-field, {result.walkable:,} walkable, "
                f"{result.nearby:,} nearby; {result.at_airline_airports:,} on-field or "
                "walkable at airline airports"
            )
        )

    def apply_corrections(self):
        result = corrections.apply(progress=self.progress)
        relinked = (
            f"{result.notes.relinked:,} notes, {result.visits.relinked:,} visits, "
            f"{result.corrections.relinked:,} corrections"
        )
        summary = (
            f"Corrections: {result.added_places:,} added places; re-linked {relinked}; "
            f"{len(result.needs_review):,} need review"
        )
        shown = result.needs_review[: corrections.REVIEW_LIMIT]
        if shown:
            more = len(result.needs_review) - len(shown)
            summary += ": " + ", ".join(shown) + (f" and {more:,} more" if more else "")
        style = self.style.WARNING if result.needs_review else self.style.SUCCESS
        self.stdout.write(style(summary))
