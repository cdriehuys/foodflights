import datetime

import pytest
from django.contrib.gis.geos import MultiPolygon, Polygon
from django.core.management import call_command

from airports.models import Airport, Runway
from personal.models import AirportNote
from pipeline import faa
from pipeline.tests.nasr import airport, runway, write_zip


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (datetime.date(2026, 11, 26), datetime.date(2026, 11, 26)),
        (datetime.date(2026, 12, 23), datetime.date(2026, 11, 26)),
        (datetime.date(2026, 12, 24), datetime.date(2026, 12, 24)),
        (datetime.date(2027, 1, 20), datetime.date(2026, 12, 24)),
        (datetime.date(2026, 11, 25), datetime.date(2026, 10, 29)),
    ],
)
def test_current_cycle(today, expected):
    assert faa.current_cycle(today) == expected


def test_download_url():
    assert faa.download_url(datetime.date(2026, 11, 26)) == (
        "https://nfdc.faa.gov/webContent/28DaySub/extra/26_Nov_2026_APT_CSV.zip"
    )


@pytest.fixture
def nasr_zip(tmp_path):
    return write_zip(
        tmp_path / "apt.zip",
        airports=[
            airport("17082.12", "TTA", ARPT_NAME="RALEIGH EXEC JETPORT"),
            airport("1.1", "PRV", FACILITY_USE_CODE="PR"),
            airport("1.2", "CLS", ARPT_STATUS="CI"),
            airport("1.3", "HEL", SITE_TYPE_CODE="H"),
            airport("1.4", "MYCB", COUNTRY_CODE="BS", STATE_CODE=""),
        ],
        runways=[
            runway("17082.12", "03/21"),
            runway("17082.12", "H1", length="", surface="CONC", cond=""),
            runway("1.1", "18/36"),
        ],
    )


@pytest.mark.django_db
def test_load_imports_public_open_us_airports(nasr_zip):
    result = faa.load(nasr_zip)

    tta = Airport.objects.get()
    assert (tta.ident, tta.name, tta.state) == ("TTA", "RALEIGH EXEC JETPORT", "NC")
    assert tta.fuel_types == ["100LL", "A1+"]
    assert tta.location.coords == (-79.10133777, 35.58243944)
    assert list(
        tta.runways.values_list("ident", "length_ft", "surface", "condition")
    ) == [
        ("03/21", 6501, "ASPH", "GOOD"),
        ("H1", None, "CONC", ""),
    ]
    assert result == faa.LoadResult(
        airports_created=1, airports_updated=0, airports_deleted=0, runways=2
    )


@pytest.mark.django_db
def test_reload_replaces_previous_data(nasr_zip, tmp_path):
    faa.load(nasr_zip)
    tta = Airport.objects.get(ident="TTA")
    boundary = MultiPolygon(
        Polygon.from_bbox((-79.11, 35.57, -79.09, 35.59)), srid=4326
    )
    Airport.objects.filter(pk=tta.pk).update(boundary=boundary)
    AirportNote.objects.create(airport=tta, text="Crew car")
    Airport.objects.create(
        site_no="9.9", ident="OLD", name="CLOSED SINCE", location=tta.location
    )

    next_cycle = write_zip(
        tmp_path / "next.zip",
        airports=[airport("17082.12", "TTA", FUEL_TYPES="100LL")],
        runways=[runway("17082.12", "03/21", length="7000")],
    )
    result = faa.load(next_cycle)

    reloaded = Airport.objects.get()
    assert reloaded.pk == tta.pk
    assert reloaded.fuel_types == ["100LL"]
    assert reloaded.boundary is not None
    assert list(Runway.objects.values_list("ident", "length_ft")) == [("03/21", 7000)]
    assert AirportNote.objects.get().airport == reloaded
    assert result == faa.LoadResult(
        airports_created=0, airports_updated=1, airports_deleted=1, runways=1
    )


@pytest.mark.django_db
def test_rebuild_command(nasr_zip, capsys):
    call_command("rebuild", only="faa", faa_zip=str(nasr_zip))

    out = capsys.readouterr().out
    assert "1 airports added, 0 updated, 0 removed; 2 runways" in out
