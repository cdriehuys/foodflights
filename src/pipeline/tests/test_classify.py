import pytest
from django.contrib.gis.geos import MultiPolygon, Polygon
from django.core.management import call_command

from personal.models import RampMark
from pipeline import classify
from pipeline.tests.geo import airport, at
from places.models import Place

ON_FIELD = Place.Classification.ON_FIELD
WALKABLE = Place.Classification.WALKABLE
NEARBY = Place.Classification.NEARBY

pytestmark = pytest.mark.django_db


def square(cx_m, cy_m, half_m):
    """A MultiPolygon square of side 2 * half_m centred cx_m east, cy_m north of KTTA."""
    corners = [
        at(cx_m + dx * half_m, cy_m + dy * half_m)
        for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1))
    ]
    return MultiPolygon(Polygon([(p.x, p.y) for p in corners]), srid=4326)


# A 2 km square field with a 100 m apron 500 m east of the reference point
BOUNDARY = square(0, 0, 1000)
RAMP = square(500, 0, 50)

counter = iter(range(1_000_000))


def place(airport, location, classification="", **ids):
    if not ids:
        ids = {"overture_id": f"ov{next(counter)}"}
    return Place.objects.create(
        name="Cafe",
        location=location,
        airport=airport,
        classification=classification,
        **ids,
    )


def classified(p):
    p.refresh_from_db()
    return p.classification, p.ramp_distance_m


def test_with_boundary_and_ramp():
    field = airport(boundary=BOUNDARY, ramp=RAMP, save=True)
    inside_far_from_ramp = place(field, at(-900))
    on_apron = place(field, at(500))
    walkable = place(field, at(1100))  # 550 m from the apron, 1,100 m from the ARP
    nearby = place(field, at(1700))

    classify.classify()

    cls, distance = classified(inside_far_from_ramp)
    assert cls == ON_FIELD
    assert distance == pytest.approx(1350, abs=5)
    assert classified(on_apron) == (ON_FIELD, 0)
    cls, distance = classified(walkable)
    assert cls == WALKABLE
    assert distance == pytest.approx(550, abs=5)
    cls, distance = classified(nearby)
    assert cls == NEARBY
    assert distance == pytest.approx(1150, abs=5)


def test_boundary_without_ramp_measures_from_reference_point():
    field = airport(boundary=BOUNDARY, save=True)
    off_field = place(field, at(0, 1050))

    classify.classify()

    cls, distance = classified(off_field)
    assert cls == NEARBY
    assert distance == pytest.approx(1050, abs=5)


def test_without_boundary_uses_fallback_radius(settings):
    settings.ON_FIELD_FALLBACK_M = 500
    settings.WALKABLE_M = 800
    field = airport(save=True)
    cafe = place(field, at(411))  # like KMTV's cafe, 411 m from the ARP
    walkable = place(field, at(0, 600))
    nearby = place(field, at(-1200))

    classify.classify()

    cls, distance = classified(cafe)
    assert cls == ON_FIELD
    assert distance == pytest.approx(411, abs=5)
    assert classified(walkable)[0] == WALKABLE
    assert classified(nearby)[0] == NEARBY


def test_uses_settings(settings):
    settings.ON_FIELD_FALLBACK_M = 100
    settings.WALKABLE_M = 300
    field = airport(save=True)
    p = place(field, at(400))

    classify.classify()

    assert classified(p)[0] == NEARBY


def test_osm_only_place_is_classified():
    field = airport(save=True)
    p = place(field, at(100), osm_id="node/1")

    classify.classify()

    assert classified(p)[0] == ON_FIELD


def test_hand_added_place_keeps_its_class_and_gets_a_distance():
    field = airport(save=True)
    p = Place.objects.create(
        name="Mine", location=at(1400), airport=field, classification=WALKABLE
    )

    classify.classify()

    cls, distance = classified(p)
    assert cls == WALKABLE
    assert distance == pytest.approx(1400, abs=5)


def test_ramp_mark_moves_the_ramp():
    field = airport(boundary=BOUNDARY, ramp=RAMP, save=True)
    p = place(field, at(-1500))  # 1,950 m from the OSM apron
    RampMark.objects.create(airport=field, location=at(-900))  # reclassifies

    cls, distance = classified(p)
    assert cls == WALKABLE
    assert distance == pytest.approx(600, abs=5)


def test_ramp_mark_does_not_move_fallback_circle():
    field = airport(save=True)
    p = place(field, at(-900))
    RampMark.objects.create(airport=field, location=at(-900))

    assert classified(p) == (WALKABLE, 0)


def test_deleting_ramp_mark_reclassifies():
    field = airport(save=True)
    p = place(field, at(-1200))
    mark = RampMark.objects.create(airport=field, location=at(-1200))
    assert classified(p)[0] == WALKABLE

    mark.delete()

    assert classified(p)[0] == NEARBY


def test_ramp_mark_reclassifies_only_its_airport():
    a, b = airport("A", save=True), airport("B", save=True)
    pa, pb = place(a, at(100)), place(b, at(100))

    RampMark.objects.create(airport=a, location=at(0))

    assert classified(pa)[0] == ON_FIELD
    assert classified(pb) == ("", None)


def test_limits_to_given_airports():
    a, b = airport("A", save=True), airport("B", save=True)
    pa, pb = place(a, at(100)), place(b, at(100))

    classify.classify(airports=[a])

    assert classified(pa)[0] == ON_FIELD
    assert classified(pb) == ("", None)


def test_rerun_corrects_stale_classes():
    field = airport(save=True)
    p = place(field, at(1200), classification=ON_FIELD)

    first = classify.classify()
    second = classify.classify()

    assert classified(p)[0] == NEARBY
    assert first == second == classify.ClassifyResult(nearby=1)


def test_result_counts():
    field = airport(save=True)
    airline = airport("RDU", location=at(0, 20_000), far_139_type="I E", save=True)
    place(field, at(100))
    place(field, at(600))
    place(field, at(1200))
    place(airline, at(0, 20_000))
    place(airline, at(0, 21_200))
    Place.objects.create(name="Mine", location=at(100), airport=field)

    result = classify.classify()

    assert result == classify.ClassifyResult(
        on_field=2, walkable=1, nearby=2, at_airline_airports=1
    )
    assert result.places == 5


def test_rebuild_command(capsys):
    field = airport(save=True)
    place(field, at(100))

    call_command("rebuild", only="classify")

    out = capsys.readouterr().out
    assert (
        "Classify: 1 on-field, 0 walkable, 0 nearby; "
        "0 on-field or walkable at airline airports"
    ) in out
