import pytest
from django.contrib.gis.geos import Point
from django.db import IntegrityError

from airports.models import Airport
from personal.models import PlaceCorrection
from places.models import Place


@pytest.fixture
def airport():
    return Airport.objects.create(
        site_no="17082.12",
        ident="TTA",
        name="Raleigh Exec Jetport at Sanford-Lee County",
        location=Point(-79.1013, 35.5824, srid=4326),
    )


def make_place(airport, name, **kwargs):
    kwargs.setdefault("classification", Place.Classification.WALKABLE)
    return Place.objects.create(
        airport=airport, name=name, location=Point(-79.1, 35.58, srid=4326), **kwargs
    )


@pytest.mark.django_db
def test_places_by_airport(airport):
    make_place(airport, "Cafe", classification=Place.Classification.ON_FIELD)
    make_place(airport, "Diner", ramp_distance_m=400)

    assert [p.name for p in airport.places.all()] == ["Cafe", "Diner"]


@pytest.mark.django_db
def test_hide_fast_food(airport):
    make_place(airport, "Cafe")
    make_place(airport, "Burger chain", is_fast_food=True)

    assert [p.name for p in airport.places.exclude(is_fast_food=True)] == ["Cafe"]


@pytest.mark.django_db
def test_places_without_source_ids(airport):
    make_place(airport, "Added by hand")
    make_place(airport, "Also added by hand")

    assert Place.objects.filter(osm_id=None, overture_id=None).count() == 2


@pytest.mark.django_db
def test_duplicate_source_id_rejected(airport):
    make_place(airport, "Cafe", osm_id="node/1")

    with pytest.raises(IntegrityError):
        make_place(airport, "Cafe again", osm_id="node/1")


@pytest.mark.parametrize(
    ("hours", "expected"), [("Mo-Fr 07:00-15:00", True), ("", False)]
)
def test_hours_known(hours, expected):
    assert Place(opening_hours=hours).hours_known is expected


@pytest.mark.django_db
def test_with_corrections_falls_back_to_pipeline_values(airport):
    make_place(airport, "Cafe", category="cafe", is_fast_food=True)

    p = Place.objects.with_corrections().get()

    assert p.effective_classification == Place.Classification.WALKABLE
    assert p.effective_category == "cafe"
    assert p.effective_is_fast_food is True
    assert p.hidden_reason == ""


@pytest.mark.django_db
def test_with_corrections_overrides(airport):
    p = make_place(airport, "Cafe", category="cafe", is_fast_food=True)
    PlaceCorrection.objects.create(
        place=p,
        classification=Place.Classification.ON_FIELD,
        category="restaurant",
        is_fast_food=False,
    )

    p = Place.objects.with_corrections().get()

    assert p.effective_classification == Place.Classification.ON_FIELD
    assert p.effective_category == "restaurant"
    assert p.effective_is_fast_food is False
    assert p.classification == Place.Classification.WALKABLE


@pytest.mark.django_db
def test_shown_hides_hidden_places(airport):
    make_place(airport, "Open")
    closed = make_place(airport, "Closed")
    PlaceCorrection.objects.create(
        place=closed, hidden_reason=PlaceCorrection.HiddenReason.CLOSED
    )

    assert [p.name for p in Place.objects.shown()] == ["Open"]
    hidden = Place.objects.with_corrections().get(name="Closed")
    assert hidden.hidden_reason == "closed"
