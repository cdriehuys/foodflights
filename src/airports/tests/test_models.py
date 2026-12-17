import pytest
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D

from airports.models import Airport, Runway

# Reference points from NASR (longitude, latitude)
KTTA = Point(-79.1011, 35.5826, srid=4326)
KMTV = Point(-79.7956, 36.6303, srid=4326)
KILM = Point(-77.9026, 34.2706, srid=4326)


def make_airport(ident, location, **kwargs):
    return Airport.objects.create(
        site_no=f"site-{ident}", ident=ident, name=ident, location=location, **kwargs
    )


@pytest.mark.django_db
def test_airport_with_runways():
    airport = make_airport("TTA", KTTA)
    Runway.objects.create(
        airport=airport, ident="03/21", length_ft=6500, surface="ASPH"
    )

    assert [r.ident for r in airport.runways.all()] == ["03/21"]
    assert str(airport) == "TTA (TTA)"


@pytest.mark.parametrize(
    ("far_139_type", "expected"),
    [("I E S 05/1973", True), ("II", False), ("", False)],
)
def test_has_airline_service(far_139_type, expected):
    assert Airport(far_139_type=far_139_type).has_airline_service is expected


@pytest.mark.django_db
def test_distance_from_home():
    make_airport("TTA", KTTA)
    make_airport("MTV", KMTV)  # ~71 nm from KTTA
    make_airport("ILM", KILM)  # ~98 nm from KTTA

    within = Airport.objects.filter(location__distance_lte=(KTTA, D(nm=80)))

    assert {a.ident for a in within} == {"TTA", "MTV"}


@pytest.mark.django_db
def test_filter_by_fuel():
    make_airport("TTA", KTTA, fuel_types=["100LL", "A"])
    make_airport("MTV", KMTV, fuel_types=["A"])

    with_avgas = Airport.objects.filter(fuel_types__contains=["100LL"])

    assert [a.ident for a in with_avgas] == ["TTA"]
