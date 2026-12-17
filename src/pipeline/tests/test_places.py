import io
import json
import math
import urllib.error

import pytest
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.management import CommandError, call_command

from airports.models import Airport
from personal.models import PlaceNote
from pipeline import places
from pipeline.places import Candidate
from pipeline.progress import Reporter
from places.models import Place

TTA = Point(-79.1013, 35.5824, srid=4326)
# ~0.001° is ~90-110 m here
QUIET = Reporter()


def at(dx_m=0, dy_m=0, origin=TTA):
    """A point dx_m east and dy_m north of `origin`."""
    return Point(
        origin.x + dx_m / (111_320 * math.cos(math.radians(origin.y))),
        origin.y + dy_m / 111_320,
        srid=4326,
    )


def ov(name, location, id_="ov1", confidence=0.9, category="restaurant"):
    return Candidate(
        name=name,
        location=location,
        overture_id=id_,
        overture_confidence=confidence,
        category=category,
        is_fast_food=category in places.FAST_FOOD_CATEGORIES,
    )


def osm(name, location, id_="node/1", amenity="restaurant", hours=""):
    return Candidate(
        name=name,
        location=location,
        osm_id=id_,
        category=amenity,
        is_fast_food=amenity == "fast_food",
        opening_hours=hours,
    )


def airport(ident="TTA", location=TTA, boundary=None, save=False):
    a = Airport(
        site_no=f"site-{ident}",
        ident=ident,
        name=ident,
        location=location,
        boundary=boundary,
    )
    if save:
        a.save()
    return a


# Overpass


def test_parse_overpass():
    data = {
        "elements": [
            {
                "type": "node",
                "id": 1,
                "lat": 35.5,
                "lon": -79.1,
                "tags": {
                    "amenity": "fast_food",
                    "name": "Burger ",
                    "opening_hours": "Mo-Fr 11:00-14:00",
                },
            },
            {
                "type": "way",
                "id": 2,
                "center": {"lat": 35.6, "lon": -79.2},
                "tags": {"amenity": "cafe", "name": "Cafe"},
            },
            {
                "type": "node",
                "id": 3,
                "lat": 35,
                "lon": -79,
                "tags": {"amenity": "pub"},
            },
        ]
    }

    burger, cafe = places.parse_overpass(data)

    assert (burger.osm_id, burger.name, burger.is_fast_food) == (
        "node/1",
        "Burger",
        True,
    )
    assert burger.opening_hours == "Mo-Fr 11:00-14:00"
    assert burger.location.coords == (-79.1, 35.5)
    assert (cafe.osm_id, cafe.category, cafe.is_fast_food) == ("way/2", "cafe", False)
    assert cafe.location.coords == (-79.2, 35.6)


def test_overpass_query_uses_south_west_north_east():
    query = places.overpass_query([(-79.2, 35.5, -79.0, 35.7)])

    assert "(35.50000,-79.20000,35.70000,-79.00000);" in query
    assert query.endswith("out center tags;")


class Opener:
    """Stands in for urlopen: each call returns or raises the next response."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.queries = []

    def __call__(self, request, timeout):
        self.queries.append(request.data)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return io.BytesIO(json.dumps(response).encode())


def http_error(code):
    return urllib.error.HTTPError("url", code, "busy", {}, None)


def test_overpass_retries_when_busy():
    opener = Opener(
        http_error(504), {"remark": "runtime error: timed out"}, {"elements": []}
    )
    sleeps, lines = [], []

    data = places.overpass(
        "q", opener=opener, sleep=sleeps.append, progress=Reporter(lines.append)
    )

    assert data == {"elements": []}
    assert sleeps == [10.0, 20.0]
    assert lines == [
        "Places: Overpass failed (HTTP 504); retrying in 10 s",
        "Places: Overpass failed (runtime error: timed out); retrying in 20 s",
    ]


def test_overpass_gives_up():
    opener = Opener(*[http_error(429)] * places.OVERPASS_ATTEMPTS)

    with pytest.raises(places.OverpassError, match="HTTP 429"):
        places.overpass("q", opener=opener, sleep=lambda s: None)


def test_overpass_does_not_retry_bad_request():
    opener = Opener(http_error(400))

    with pytest.raises(places.OverpassError, match="HTTP 400"):
        places.overpass("q", opener=opener, sleep=lambda s: None)
    assert len(opener.queries) == 1


def test_fetch_osm_batches_and_deduplicates(monkeypatch):
    monkeypatch.setattr(places, "OVERPASS_BATCH", 2)
    element = {
        "type": "node",
        "id": 7,
        "lat": 35.58,
        "lon": -79.1,
        "tags": {"amenity": "cafe", "name": "Cafe"},
    }
    opener = Opener({"elements": [element]}, {"elements": [element]})
    areas = places.search_areas([airport("A"), airport("B"), airport("C")])

    found = places.fetch_osm(areas, QUIET, opener=opener, sleep=lambda s: None)

    assert len(opener.queries) == 2
    assert [p.osm_id for p in found] == ["node/7"]


# Merging and filtering


def test_merge_same_name_nearby():
    merged = places.merge(
        [ov("Joe's Diner", TTA, category="casual_eatery")],
        [osm("Joes Diner", at(100), hours="Mo 08:00-14:00")],
        QUIET,
    )

    assert len(merged) == 1
    place = merged[0]
    assert (place.overture_id, place.osm_id) == ("ov1", "node/1")
    assert place.name == "Joes Diner"
    assert place.opening_hours == "Mo 08:00-14:00"
    assert place.overture_confidence == 0.9
    assert place.category == "casual_eatery"


def test_merge_any_name_when_very_close():
    merged = places.merge([ov("Cafe", TTA)], [osm("Airport Grill", at(10))], QUIET)

    assert len(merged) == 1


def test_no_merge_different_names_apart():
    merged = places.merge([ov("Cafe", TTA)], [osm("Grill", at(50))], QUIET)

    assert len(merged) == 2


def test_no_merge_same_name_far_apart():
    merged = places.merge([ov("Subway", TTA)], [osm("Subway", at(300))], QUIET)

    assert len(merged) == 2


def test_merge_one_osm_place_per_overture_place():
    merged = places.merge(
        [ov("Cafe", TTA)],
        [osm("Cafe", at(60), id_="node/far"), osm("Cafe", at(20), id_="node/near")],
        QUIET,
    )

    assert sorted((p.overture_id, p.osm_id) for p in merged if p.overture_id) == [
        ("ov1", "node/near")
    ]
    assert [p.osm_id for p in merged if not p.overture_id] == ["node/far"]


def test_merge_fast_food_from_either_source():
    (merged,) = places.merge(
        [ov("Burger", TTA)], [osm("Burger", at(5), amenity="fast_food")], QUIET
    )

    assert merged.is_fast_food


def test_drop_low_confidence():
    low = ov("Low", TTA, id_="low", confidence=0.3)
    low_in_osm = ov("Both", TTA, id_="both", confidence=0.3)
    low_in_osm.osm_id = "node/1"
    kept = places.drop_low_confidence(
        [ov("High", TTA, id_="high", confidence=0.5), low, low_in_osm, osm("O", TTA)]
    )

    assert [p.name for p in kept] == ["High", "Both", "O"]


# Airports


def test_assign_nearest_airport(settings):
    settings.ON_FIELD_FALLBACK_M = 500
    near = airport("NEAR", location=at(1000))
    far = airport("FAR", location=at(-1500))
    place = ov("Cafe", TTA)

    (assigned,) = places.assign_airports(
        [place], places.search_areas([far, near]), QUIET
    )

    assert assigned.airport is near


def test_assign_drops_places_out_of_range(settings):
    settings.ON_FIELD_FALLBACK_M = 500
    settings.NEARBY_M = 1500
    area = places.search_areas([airport()])

    # The fallback circle reaches 500 m, so 1,900 m from the reference point is 1,400 m
    # from the on-field area
    assert places.assign_airports([ov("In", at(1900))], area, QUIET)
    assert not places.assign_airports([ov("Out", at(2100))], area, QUIET)


def test_assign_measures_from_boundary(settings):
    settings.NEARBY_M = 1500
    # A boundary reaching 3 km east of the reference point
    boundary = Polygon.from_bbox(
        (TTA.x - 0.005, TTA.y - 0.005, at(3000).x, TTA.y + 0.005)
    )
    boundary.srid = 4326
    big = airport(boundary=MultiPolygon(boundary, srid=4326))

    assert [
        p.name
        for p in places.assign_airports(
            [ov("Inside", at(2500)), ov("Too far", at(5000))],
            places.search_areas([big]),
            QUIET,
        )
    ] == ["Inside"]


# Saving


def candidate(airport, name="Cafe", **kwargs):
    kwargs.setdefault("overture_id", "ov1")
    return Candidate(name=name, location=TTA, airport=airport, **kwargs)


@pytest.mark.django_db
def test_apply_creates_updates_and_deletes():
    tta = airport(save=True)
    places.apply(
        [candidate(tta, overture_id="ov1"), candidate(tta, overture_id="gone")]
    )
    pk = Place.objects.get(overture_id="ov1").pk

    result = places.apply(
        [
            candidate(tta, "Renamed", overture_id="ov1"),
            candidate(tta, overture_id="ov2"),
        ]
    )

    assert (result.created, result.updated, result.deleted) == (1, 1, 1)
    assert Place.objects.get(overture_id="ov1").pk == pk
    assert Place.objects.get(pk=pk).name == "Renamed"
    assert set(Place.objects.values_list("overture_id", flat=True)) == {"ov1", "ov2"}
    assert Place.objects.get(overture_id="ov2").classification == ""


@pytest.mark.django_db
def test_apply_keeps_hand_added_places():
    tta = airport(save=True)
    Place.objects.create(
        name="Mine", location=TTA, airport=tta, classification="walkable"
    )

    places.apply([])

    assert Place.objects.get().name == "Mine"


@pytest.mark.django_db
def test_apply_combines_rows_when_sources_merge():
    tta = airport(save=True)
    places.apply(
        [
            candidate(tta, overture_id="ov1"),
            candidate(tta, overture_id=None, osm_id="node/1"),
        ]
    )
    ov_pk = Place.objects.get(overture_id="ov1").pk

    result = places.apply([candidate(tta, overture_id="ov1", osm_id="node/1")])

    assert (result.created, result.updated, result.deleted) == (0, 1, 1)
    place = Place.objects.get()
    assert (place.pk, place.overture_id, place.osm_id) == (ov_pk, "ov1", "node/1")


@pytest.mark.django_db
def test_apply_splits_a_row_when_sources_diverge():
    tta = airport(save=True)
    places.apply([candidate(tta, overture_id="ov1", osm_id="node/1")])

    places.apply(
        [
            candidate(tta, "Overture", overture_id="ov1"),
            candidate(tta, "OSM", overture_id=None, osm_id="node/1"),
        ]
    )

    assert sorted(Place.objects.values_list("name", "overture_id", "osm_id")) == [
        ("OSM", None, "node/1"),
        ("Overture", "ov1", None),
    ]


@pytest.mark.django_db
def test_apply_clears_classification_when_airport_changes():
    tta, other = airport(save=True), airport("OTH", save=True)
    places.apply([candidate(tta)])
    Place.objects.update(classification="walkable", ramp_distance_m=300)

    places.apply([candidate(tta, "Same airport")])
    assert Place.objects.get().classification == "walkable"

    places.apply([candidate(other)])
    place = Place.objects.get()
    assert (place.classification, place.ramp_distance_m) == ("", None)


@pytest.mark.django_db
def test_apply_keeps_notes_linked():
    tta = airport(save=True)
    places.apply([candidate(tta)])
    note = PlaceNote.objects.create(place=Place.objects.get(), text="Good pie")

    places.apply([candidate(tta, "Cafe (renamed)")])

    note.refresh_from_db()
    assert note.place.name == "Cafe (renamed)"


# Command


def test_rebuild_command(monkeypatch, capsys):
    def load(release, progress):
        progress.say("Places: working")
        return places.LoadResult(release="2026-12-16.0", created=3, updated=2)

    monkeypatch.setattr(places, "load", load)
    call_command("rebuild", only="places")

    out = capsys.readouterr().out
    assert "Places: working" in out
    assert "Places (2026-12-16.0): 5 near airports (3 added, 2 updated" in out


def test_rebuild_command_overpass_failure(monkeypatch):
    def load(release, progress):
        raise places.OverpassError("busy")

    monkeypatch.setattr(places, "load", load)
    with pytest.raises(CommandError, match="Couldn't read OSM places: busy"):
        call_command("rebuild", only="places")
