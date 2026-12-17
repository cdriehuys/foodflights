import pytest
from django.contrib.gis.geos import Point
from django.test import override_settings
from django.urls import reverse

from airports.models import Airport, Runway
from personal.models import PlaceCorrection
from places.models import Place

pytestmark = pytest.mark.django_db

ON_FIELD = Place.Classification.ON_FIELD
WALKABLE = Place.Classification.WALKABLE
NEARBY = Place.Classification.NEARBY


def make_airport(ident, lon, lat, **kwargs):
    return Airport.objects.create(
        site_no=f"{ident}.1",
        ident=ident,
        name=f"{ident} Airport",
        location=Point(lon, lat, srid=4326),
        **kwargs,
    )


def make_place(airport, name, classification=WALKABLE, **kwargs):
    return Place.objects.create(
        airport=airport,
        name=name,
        location=Point(airport.location.x, airport.location.y + 0.001, srid=4326),
        classification=classification,
        **kwargs,
    )


@pytest.fixture
def home():
    return make_airport("TTA", -79.1013, 35.5824)


def json_idents(client):
    response = client.get(reverse("web:airports_json"))
    assert response.status_code == 200
    return [a["ident"] for a in response.json()["airports"]]


def list_idents(client):
    response = client.get(reverse("web:list"))
    assert response.status_code == 200
    return [a.ident for a in response.context["airports"]]


@pytest.mark.parametrize(
    "url",
    [
        reverse("web:map"),
        reverse("web:list"),
        reverse("web:airports_json"),
        reverse("web:airport_detail", args=["TTA"]),
    ],
)
def test_login_required(client, url):
    response = client.get(url)

    assert response.status_code == 302
    assert response.url.startswith(reverse("admin:login"))


def test_map_page(admin_client, home):
    response = admin_client.get(reverse("web:map"))

    assert response.status_code == 200
    assert response.context["map_options"]["centre"] == [35.5824, -79.1013]


@override_settings(HOME_AIRPORT="NOPE")
def test_map_page_without_home(admin_client, settings):
    response = admin_client.get(reverse("web:map"))

    lon, lat = settings.DEFAULT_MAP_CENTRE
    assert response.context["map_options"]["centre"] == [lat, lon]


def test_only_airports_with_food(admin_client, home):
    for ident, places in [
        ("WLK", [("Diner", WALKABLE, {})]),
        ("ONF", [("Cafe", ON_FIELD, {})]),
        ("NBY", [("Far diner", NEARBY, {})]),
        ("FST", [("Burger chain", WALKABLE, {"is_fast_food": True})]),
        ("NONE", []),
    ]:
        airport = make_airport(ident, -79.0, 35.6)
        for name, classification, kwargs in places:
            make_place(airport, name, classification, **kwargs)
    hidden = make_place(make_airport("HID", -79.0, 35.6), "Closed cafe", ON_FIELD)
    PlaceCorrection.objects.create(
        place=hidden, hidden_reason=PlaceCorrection.HiddenReason.CLOSED
    )

    assert sorted(json_idents(admin_client)) == ["ONF", "WLK"]
    assert sorted(list_idents(admin_client)) == ["ONF", "WLK"]


def test_corrections_apply(admin_client, home):
    promoted = make_place(make_airport("UP", -79.0, 35.6), "Diner", NEARBY)
    PlaceCorrection.objects.create(place=promoted, classification=WALKABLE)
    demoted = make_place(make_airport("DOWN", -79.0, 35.6), "Diner", WALKABLE)
    PlaceCorrection.objects.create(place=demoted, classification=NEARBY)
    not_fast = make_place(
        make_airport("SLOW", -79.0, 35.6), "Diner", WALKABLE, is_fast_food=True
    )
    PlaceCorrection.objects.create(place=not_fast, is_fast_food=False)

    assert sorted(json_idents(admin_client)) == ["SLOW", "UP"]


def test_best_classification_and_counts(admin_client, home):
    both = make_airport("BOTH", -79.0, 35.6, far_139_type="I E")
    make_place(both, "Cafe", ON_FIELD)
    make_place(both, "Diner", WALKABLE)
    make_place(both, "Pub", WALKABLE)
    make_place(both, "Far", NEARBY)
    walk = make_airport("WALK", -79.0, 35.7)
    make_place(walk, "Diner", WALKABLE)

    response = admin_client.get(reverse("web:airports_json"))

    airports = {a["ident"]: a for a in response.json()["airports"]}
    assert airports["BOTH"] | {"distance_nm": None} == {
        "ident": "BOTH",
        "name": "BOTH Airport",
        "city": "",
        "state": "",
        "lat": 35.6,
        "lon": -79.0,
        "best": "on_field",
        "on_field": 1,
        "walkable": 2,
        "airline": True,
        "distance_nm": None,
        "url": reverse("web:airport_detail", args=["BOTH"]),
    }
    assert airports["BOTH"]["distance_nm"] == 5
    assert airports["WALK"]["best"] == "walkable"
    assert airports["WALK"]["airline"] is False


def test_list_nearest_first(admin_client, home):
    for ident, lon in [("FAR", -77.0), ("NEAR", -79.05), ("MID", -78.5)]:
        make_place(make_airport(ident, lon, 35.5824), "Diner")

    assert list_idents(admin_client) == ["NEAR", "MID", "FAR"]


@override_settings(HOME_AIRPORT="NOPE")
def test_list_without_home(admin_client):
    make_place(make_airport("ABC", -79.0, 35.6), "Diner")

    response = admin_client.get(reverse("web:list"))

    assert response.status_code == 200
    assert [a.distance_nm for a in response.context["airports"]] == [None]


def test_detail_lists_food_in_order(admin_client, home):
    airport = make_airport("ABC", -79.0, 35.6)
    make_place(airport, "Far walk", WALKABLE, ramp_distance_m=700)
    make_place(airport, "Near walk", WALKABLE, ramp_distance_m=200)
    make_place(airport, "Cafe", ON_FIELD, ramp_distance_m=900)
    make_place(airport, "Far diner", NEARBY)
    make_place(airport, "Burger chain", ON_FIELD, is_fast_food=True)
    Runway.objects.create(airport=airport, ident="03/21", length_ft=5500)

    response = admin_client.get(reverse("web:airport_detail", args=["abc"]))

    assert response.status_code == 200
    assert [p.name for p in response.context["places"]] == [
        "Cafe",
        "Near walk",
        "Far walk",
    ]
    assert [p["name"] for p in response.context["map_data"]["places"]] == [
        "Cafe",
        "Near walk",
        "Far walk",
    ]
    assert b"03/21" in response.content


def test_detail_hours(admin_client, home):
    airport = make_airport("ABC", -79.0, 35.6)
    make_place(airport, "Known", opening_hours="Mo-Fr 07:00-15:00")
    make_place(airport, "Unknown & co")

    response = admin_client.get(reverse("web:airport_detail", args=["ABC"]))

    content = response.content.decode()
    assert "Hours: Mo-Fr 07:00-15:00" in content
    assert content.count("Hours unknown") == 1
    unknown = next(p for p in response.context["places"] if p.name == "Unknown & co")
    assert unknown.link_out.startswith("https://www.google.com/maps/search/?api=1")
    assert "Unknown+%26+co" in unknown.link_out


def test_detail_airline_warning(admin_client, home):
    airline = make_airport("RDU", -78.79, 35.88, far_139_type="I E")

    response = admin_client.get(reverse("web:airport_detail", args=["RDU"]))
    assert b"behind security" in response.content
    assert response.context["places"] == []
    assert b"No food on the field" in response.content

    airline.far_139_type = ""
    airline.save()
    response = admin_client.get(reverse("web:airport_detail", args=["RDU"]))
    assert b"behind security" not in response.content


def test_detail_unknown_airport(admin_client):
    response = admin_client.get(reverse("web:airport_detail", args=["NOPE"]))

    assert response.status_code == 404
