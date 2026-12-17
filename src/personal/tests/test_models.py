import datetime

import pytest
from django.contrib.gis.geos import Point
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from airports.models import Airport
from personal.models import AirportNote, PlaceCorrection, PlaceNote, RampMark, Visit
from places.models import Place

TTA = Point(-79.1013, 35.5824, srid=4326)
CAFE = Point(-79.1, 35.58, srid=4326)


def make_airport():
    return Airport.objects.create(
        site_no="17082.12", ident="TTA", name="Raleigh Exec", location=TTA
    )


@pytest.fixture
def airport():
    return make_airport()


@pytest.fixture
def place(airport):
    return Place.objects.create(
        airport=airport,
        name="Cafe",
        location=CAFE,
        osm_id="node/1",
        overture_id="ov-1",
        classification=Place.Classification.WALKABLE,
    )


@pytest.mark.django_db
def test_snapshot_copied_from_place(place):
    correction = PlaceCorrection.objects.create(
        place=place, classification=Place.Classification.ON_FIELD
    )

    assert (correction.osm_id, correction.overture_id) == ("node/1", "ov-1")
    assert correction.place_name == "Cafe"
    assert correction.place_location.equals(CAFE)
    assert correction.is_matched


@pytest.mark.django_db
def test_place_rebuild_keeps_corrections_and_notes(place):
    PlaceCorrection.objects.create(
        place=place, hidden_reason=PlaceCorrection.HiddenReason.CLOSED
    )
    PlaceNote.objects.create(place=place, text="Great pie")

    place.delete()

    correction = PlaceCorrection.objects.get()
    assert correction.place is None
    assert not correction.is_matched
    assert (correction.osm_id, correction.place_name) == ("node/1", "Cafe")
    assert PlaceNote.objects.get().place_name == "Cafe"


@pytest.mark.django_db
def test_airport_rebuild_keeps_personal_data(airport):
    AirportNote.objects.create(airport=airport, text="Crew car")
    Visit.objects.create(airport=airport, date=datetime.date(2026, 12, 1))
    RampMark.objects.create(airport=airport, location=TTA)

    airport.delete()
    reimported = make_airport()

    assert AirportNote.objects.get().airport == reimported
    assert Visit.objects.get().airport == reimported
    assert RampMark.objects.get().airport == reimported


@pytest.mark.django_db
def test_one_correction_per_source_place(place):
    PlaceCorrection.objects.create(place=place)

    with pytest.raises(IntegrityError):
        PlaceCorrection.objects.create(osm_id="node/1", place_name="Cafe")


@pytest.mark.django_db
def test_corrections_without_source_ids():
    PlaceCorrection.objects.create(place_name="Added cafe", place_location=CAFE)
    PlaceCorrection.objects.create(place_name="Another", place_location=CAFE)

    assert PlaceCorrection.objects.count() == 2


@pytest.mark.django_db
def test_visit_with_and_without_place(airport, place):
    Visit.objects.create(airport=airport, date=datetime.date(2026, 11, 1))
    Visit.objects.create(airport=airport, date=datetime.date(2026, 12, 1), place=place)

    assert [v.place_name for v in Visit.objects.all()] == ["Cafe", ""]


def test_place_note_needs_a_place():
    with pytest.raises(ValidationError):
        PlaceNote(text="Where?").clean()


@pytest.mark.django_db
def test_one_correction_per_place(place):
    PlaceCorrection.objects.create(place=place)
    second = PlaceCorrection(place=place)
    second.overture_id = second.osm_id = None

    with pytest.raises(IntegrityError):
        # Skip save()'s snapshot copy, which would hit the source ID constraints first
        PlaceCorrection.objects.bulk_create([second])


@pytest.mark.django_db
def test_needs_review(place):
    note = PlaceNote.objects.create(place=place, text="Pie")
    assert not note.needs_review

    place.delete()
    note.refresh_from_db()

    assert note.needs_review
    assert not PlaceNote(text="No place").needs_review
