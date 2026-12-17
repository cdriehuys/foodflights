import datetime

import pytest
from django.core.management import call_command

from personal.models import AddedPlace, PlaceCorrection, PlaceNote, Visit
from pipeline import corrections
from pipeline.tests.geo import airport, at
from places.models import Place

pytestmark = pytest.mark.django_db

WALKABLE = Place.Classification.WALKABLE
ON_FIELD = Place.Classification.ON_FIELD


@pytest.fixture
def tta():
    return airport(save=True)


def place(airport, name="Cafe", location=None, **kwargs):
    return Place.objects.create(
        airport=airport, name=name, location=location or at(100), **kwargs
    )


def rebuilt(old, **changes):
    """Delete `old` and create its replacement, as a rebuild does."""
    fields = {
        "airport": old.airport,
        "name": old.name,
        "location": old.location,
        "overture_id": old.overture_id,
        "osm_id": old.osm_id,
    }
    old.delete()
    return Place.objects.create(**{**fields, **changes})


def reloaded(obj):
    obj.refresh_from_db()
    return obj


# Re-linking


def test_relink_by_overture_id(tta):
    old = place(tta, overture_id="ov1")
    note = PlaceNote.objects.create(place=old, text="Pie")
    new = rebuilt(old, name="Cafe (renamed)", location=at(900))

    corrections.apply()

    note = reloaded(note)
    assert note.place == new
    assert note.place_name == "Cafe (renamed)"


def test_relink_by_osm_id(tta):
    old = place(tta, osm_id="node/1", overture_id="ov1")
    note = PlaceNote.objects.create(place=old, text="Pie")
    new = rebuilt(old, overture_id="ov2", location=at(900))

    corrections.apply()

    note = reloaded(note)
    assert note.place == new
    assert note.overture_id == "ov2"


@pytest.mark.parametrize(
    "name, dx_m, matches",
    [
        ("Joe's Cafe", 140, True),
        ("JOES CAFE", 140, True),
        ("Joe's Cafe", 300, False),
        ("Grill", 10, False),
    ],
)
def test_relink_by_name_and_location(tta, name, dx_m, matches):
    old = place(tta, name="Joe's Cafe", overture_id="ov1")
    note = PlaceNote.objects.create(place=old, text="Pie")
    new = rebuilt(old, overture_id="ov2", name=name, location=at(100 + dx_m))

    corrections.apply()

    assert reloaded(note).place == (new if matches else None)


def test_relink_closest_name_match(tta):
    note = PlaceNote.objects.create(place_name="Cafe", place_location=at(0), text="x")
    place(tta, location=at(100), overture_id="far")
    near = place(tta, location=at(30), overture_id="near")

    corrections.apply()

    assert reloaded(note).place == near


def test_matched_reference_snapshot_refreshed(tta):
    p = place(tta, overture_id="ov1")
    note = PlaceNote.objects.create(place=p, text="Pie")
    Place.objects.filter(pk=p.pk).update(osm_id="node/9", name="New name")

    result = corrections.apply()

    note = reloaded(note)
    assert (note.osm_id, note.place_name) == ("node/9", "New name")
    assert result.notes.kept == 1


def test_unmatched_reference_kept_for_review(tta):
    old = place(tta, name="Gone", overture_id="ov1")
    correction = PlaceCorrection.objects.create(place=old, classification=ON_FIELD)
    old.delete()

    result = corrections.apply()

    correction = reloaded(correction)
    assert correction.needs_review
    assert (correction.overture_id, correction.place_name) == ("ov1", "Gone")
    assert result.corrections.unmatched == 1
    assert result.needs_review == ["Gone (correction)"]


def test_visit_without_place_needs_no_review(tta):
    Visit.objects.create(airport=tta, date=datetime.date(2026, 12, 1))

    result = corrections.apply()

    assert result.needs_review == []
    assert not Visit.objects.get().needs_review


def test_correction_does_not_take_a_corrected_place(tta):
    p = place(tta, name="Cafe", overture_id="ov1")
    PlaceCorrection.objects.create(place=p, classification=ON_FIELD)
    stale = PlaceCorrection.objects.create(
        place_name="Cafe", place_location=at(100), classification=WALKABLE
    )

    corrections.apply()

    assert reloaded(stale).place is None


def test_source_id_conflict_cleared_on_unmatched_correction(tta):
    a = place(tta, name="A", overture_id="ov-a", location=at(0))
    b = place(tta, name="B", overture_id="ov-b", location=at(1000))
    kept = PlaceCorrection.objects.create(place=a)
    stale = PlaceCorrection.objects.create(place=b)
    b.delete()
    # The source now gives B's Overture ID to A
    Place.objects.filter(pk=a.pk).update(overture_id="ov-b")

    corrections.apply()

    kept, stale = reloaded(kept), reloaded(stale)
    assert (kept.place, kept.overture_id) == (a, "ov-b")
    assert stale.place is None
    assert stale.overture_id is None
    assert stale.place_name == "B"


# Added places


def added(airport, name="Hangar Grill", **kwargs):
    kwargs.setdefault("location", at(200))
    kwargs.setdefault("classification", ON_FIELD)
    return AddedPlace.objects.create(airport=airport, name=name, **kwargs)


def test_saving_added_place_creates_and_updates_its_row(tta):
    a = added(tta)

    row = Place.objects.get()
    assert reloaded(a).place == row
    assert (row.name, row.classification, row.overture_id) == (
        "Hangar Grill",
        ON_FIELD,
        None,
    )
    assert row.ramp_distance_m == pytest.approx(200, abs=5)

    a.name = "Hangar Grille"
    a.save()

    assert Place.objects.get().name == "Hangar Grille"


def test_deleting_added_place_deletes_its_row(tta):
    added(tta).delete()

    assert not Place.objects.exists()


def test_rebuild_recreates_added_place_rows(tta):
    a = added(tta)
    Place.objects.all().delete()  # e.g. the airport was re-imported

    corrections.apply()

    assert reloaded(a).place == Place.objects.get()


def test_orphan_hand_made_rows_deleted(tta):
    place(tta, name="Orphan")
    pipeline = place(tta, name="Pipeline", overture_id="ov1")

    corrections.apply()

    assert list(Place.objects.all()) == [pipeline]


def test_added_place_at_missing_airport_needs_review(tta):
    a = AddedPlace.objects.create(
        airport_id="closed", name="Lost", location=at(0), classification=ON_FIELD
    )

    result = corrections.apply()

    assert reloaded(a).needs_review
    assert result.needs_review == ["Lost (added place)"]
    assert result.added_places == 0


def test_note_on_added_place_survives_rebuild(tta):
    a = added(tta)
    note = PlaceNote.objects.create(place=reloaded(a).place, text="Great")
    Place.objects.all().delete()

    corrections.apply()

    assert reloaded(note).place == reloaded(a).place is not None


# Command


def test_rebuild_command(tta, capsys):
    old = place(tta, overture_id="ov1")
    PlaceNote.objects.create(place=old, text="Pie")
    rebuilt(old)
    gone = place(tta, name="Gone", overture_id="ov2", location=at(5000))
    PlaceCorrection.objects.create(place=gone)
    gone.delete()

    call_command("rebuild", only="corrections")

    out = capsys.readouterr().out
    assert (
        "Corrections: 0 added places; re-linked 1 notes, 0 visits, 0 corrections; "
        "1 need review: Gone (correction)"
    ) in out
