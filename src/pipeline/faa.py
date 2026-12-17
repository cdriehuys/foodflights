"""Airports and runways from the FAA's NASR data, published on a 28-day cycle.

See https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/
"""

import csv
import datetime
import io
import shutil
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from django.contrib.gis.geos import Point
from django.db import transaction

from airports.models import Airport, Runway

# Any known cycle effective date; cycles repeat every 28 days from it.
KNOWN_CYCLE = datetime.date(2026, 11, 26)
CYCLE_LENGTH = datetime.timedelta(days=28)

DOWNLOAD_URL = "https://nfdc.faa.gov/webContent/28DaySub/extra/{cycle}_APT_CSV.zip"

# Fields the import owns. Boundary and ramp come from OpenStreetMap and are left alone.
AIRPORT_FIELDS = (
    "ident",
    "name",
    "city",
    "state",
    "location",
    "fuel_types",
    "far_139_type",
)


def current_cycle(today):
    """The effective date of the NASR cycle in effect on `today`."""
    return KNOWN_CYCLE + ((today - KNOWN_CYCLE) // CYCLE_LENGTH) * CYCLE_LENGTH


def download_url(cycle):
    return DOWNLOAD_URL.format(cycle=cycle.strftime("%d_%b_%Y"))


def download(cycle, dest_dir):
    """Download the cycle's airport CSVs into `dest_dir` and return the zip's path."""
    path = Path(dest_dir) / f"apt_{cycle.isoformat()}.zip"
    with (
        urllib.request.urlopen(download_url(cycle), timeout=120) as resp,
        path.open("wb") as f,
    ):
        shutil.copyfileobj(resp, f)
    return path


def _rows(zip_path, name):
    with zipfile.ZipFile(zip_path) as zf, zf.open(name) as raw:
        yield from csv.DictReader(io.TextIOWrapper(raw, encoding="latin-1"))


def read_airports(zip_path):
    """Public-use, open US airports, as field values for `Airport`."""
    for r in _rows(zip_path, "APT_BASE.csv"):
        if (
            r["SITE_TYPE_CODE"] == "A"
            and r["FACILITY_USE_CODE"] == "PU"
            and r["ARPT_STATUS"] == "O"
            and r["COUNTRY_CODE"] == "US"
        ):
            yield {
                "site_no": r["SITE_NO"],
                "ident": r["ARPT_ID"],
                "name": r["ARPT_NAME"],
                "city": r["CITY"],
                "state": r["STATE_CODE"],
                "location": Point(
                    float(r["LONG_DECIMAL"]), float(r["LAT_DECIMAL"]), srid=4326
                ),
                "fuel_types": [f for f in r["FUEL_TYPES"].split(",") if f],
                "far_139_type": r["FAR_139_TYPE_CODE"],
            }


def read_runways(zip_path, site_nos):
    """Runways of the airports in `site_nos`, as field values for `Runway` plus the
    airport's site number."""
    for r in _rows(zip_path, "APT_RWY.csv"):
        if r["SITE_NO"] in site_nos:
            yield {
                "site_no": r["SITE_NO"],
                "ident": r["RWY_ID"],
                "length_ft": int(r["RWY_LEN"]) if r["RWY_LEN"] else None,
                "surface": r["SURFACE_TYPE_CODE"],
                "condition": r["COND"],
            }


@dataclass
class LoadResult:
    airports_created: int
    airports_updated: int
    airports_deleted: int
    runways: int


@transaction.atomic
def load(zip_path):
    """Replace airports and runways with the contents of a NASR airport zip.

    Airports are updated in place by FAA site number, so their primary keys are kept.
    Airports no longer in the data are deleted along with their runways and places;
    personal data refers to airports by site number and is unaffected (ADR 0003).
    """
    airports = [Airport(**values) for values in read_airports(zip_path)]
    site_nos = {a.site_no for a in airports}
    existing = set(Airport.objects.values_list("site_no", flat=True))

    # Delete first, so an identifier moving to a new site doesn't clash with the old one
    removed = Airport.objects.exclude(site_no__in=site_nos)
    deleted = removed.count()
    removed.delete()
    Airport.objects.bulk_create(
        airports,
        update_conflicts=True,
        unique_fields=("site_no",),
        update_fields=AIRPORT_FIELDS,
        batch_size=1000,
    )

    pks = dict(Airport.objects.values_list("site_no", "pk"))
    Runway.objects.all().delete()
    runways = Runway.objects.bulk_create(
        (
            Runway(airport_id=pks[values.pop("site_no")], **values)
            for values in read_runways(zip_path, site_nos)
        ),
        batch_size=1000,
    )

    return LoadResult(
        airports_created=len(site_nos - existing),
        airports_updated=len(site_nos & existing),
        airports_deleted=deleted,
        runways=len(runways),
    )
