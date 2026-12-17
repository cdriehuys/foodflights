import pytest
from django.contrib.gis.geos import Point, Polygon

from airports.models import Airport
from pipeline import osm, overture

TTA = Point(-79.1013, 35.5824, srid=4326)
# ~0.001° is ~90-110 m here


def box(x, y, half=0.005):
    return Polygon.from_bbox((x - half, y - half, x + half, y + half))


def aerodrome(geom, osm_id="way/1", **tags):
    geom.srid = 4326
    return osm.Aeroway(osm_id=osm_id, kind="aerodrome", tags=tags, geometry=geom)


def apron(geom, osm_id="way/9"):
    geom.srid = 4326
    return osm.Aeroway(osm_id=osm_id, kind="apron", tags={}, geometry=geom)


def airport(ident="TTA", location=TTA, site_no=None):
    return Airport(site_no=site_no or f"site-{ident}", ident=ident, location=location)


def match(airports, aerodromes):
    return {k: v.osm_id for k, v in osm.match_boundaries(airports, aerodromes).items()}


def test_osm_id():
    assert osm.osm_id("w244191736@5") == "way/244191736"
    assert osm.osm_id("r42@1") == "relation/42"


def test_tag_match_beats_closer_untagged_polygon():
    containing = aerodrome(box(TTA.x, TTA.y), osm_id="way/near")
    tagged = aerodrome(box(TTA.x + 0.01, TTA.y), osm_id="way/tagged", icao="KTTA")

    assert match([airport()], [containing, tagged]) == {"site-TTA": "way/tagged"}


def test_multiple_values_in_tag():
    tagged = aerodrome(box(TTA.x, TTA.y), faa="TTA;XYZ")

    assert match([airport()], [tagged]) == {"site-TTA": "way/1"}


def test_containing_polygon():
    assert match([airport()], [aerodrome(box(TTA.x, TTA.y))]) == {"site-TTA": "way/1"}


def test_nearest_within_range():
    near = aerodrome(box(TTA.x + 0.02, TTA.y, half=0.005), osm_id="way/near")  # ~1.4 km
    far = aerodrome(box(TTA.x + 0.06, TTA.y, half=0.005), osm_id="way/far")  # ~5 km

    assert match([airport()], [near, far]) == {"site-TTA": "way/near"}
    assert match([airport()], [far]) == {}


def test_polygon_tagged_for_another_airport_not_taken():
    other = aerodrome(box(TTA.x, TTA.y), faa="ABC")

    assert match([airport()], [other]) == {}


def test_ramp_is_aprons_inside_boundary():
    boundary = box(TTA.x, TTA.y, half=0.01)
    boundary.srid = 4326
    inside = apron(box(TTA.x + 0.005, TTA.y, half=0.001), osm_id="way/in")
    outside = apron(box(TTA.x + 0.05, TTA.y, half=0.001), osm_id="way/out")

    ramp = osm.ramp_for(boundary, osm.GridIndex([inside, outside]))

    assert ramp.geom_type == "MultiPolygon"
    assert ramp.equals(inside.geometry)
    assert osm.ramp_for(None, osm.GridIndex([inside])) is None


@pytest.mark.django_db
def test_apply_sets_and_clears_boundaries():
    tta = Airport.objects.create(
        site_no="17082.12", ident="TTA", name="TTA", location=TTA
    )
    mtv_point = Point(-79.7956, 36.6303, srid=4326)
    mtv = Airport.objects.create(
        site_no="2", ident="MTV", name="MTV", location=mtv_point
    )
    osm.apply(
        [aerodrome(box(mtv_point.x, mtv_point.y))], release="old"
    )  # MTV had a boundary
    assert Airport.objects.get(pk=mtv.pk).boundary is not None

    result = osm.apply(
        [
            aerodrome(box(TTA.x, TTA.y), icao="KTTA"),
            apron(box(TTA.x, TTA.y, half=0.001)),
        ],
        release="2026-12-16.0",
    )

    tta.refresh_from_db()
    mtv.refresh_from_db()
    assert tta.boundary.geom_type == "MultiPolygon"
    assert tta.ramp is not None
    assert mtv.boundary is None and mtv.ramp is None
    assert result == osm.LoadResult(
        release="2026-12-16.0", airports=2, with_boundary=1, with_ramp=1
    )


def test_on_field_area_falls_back_to_circle(settings):
    settings.ON_FIELD_FALLBACK_M = 500
    from airports.geometry import local_srs, to_local

    area = airport().on_field_area()
    local = to_local(area, local_srs(TTA))
    radii = [(x * x + y * y) ** 0.5 for x, y in local.coords[0]]

    assert min(radii) == pytest.approx(500, abs=1)
    assert max(radii) == pytest.approx(500, abs=1)


def test_on_field_area_uses_boundary():
    boundary = osm._multipolygon(aerodrome(box(TTA.x, TTA.y)).geometry)
    a = airport()
    a.boundary = boundary

    assert a.on_field_area() == boundary


def test_latest_release(monkeypatch):
    monkeypatch.setattr(
        overture,
        "list_releases",
        lambda con: ["2026-11-18.0", "2026-12-16.0", "2026-12-16.1", "2026-10-21.0"],
    )

    assert overture.latest_release(con=None) == "2026-12-16.1"
