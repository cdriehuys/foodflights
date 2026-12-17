import json
import re

import pytest
from django.contrib.gis.geos import Point
from django.urls import reverse

from airports.admin import DEFAULT_MAP_CENTRE, MAP_ZOOM
from airports.models import Airport

pytestmark = pytest.mark.django_db


def map_options(response, field):
    script = re.search(
        rf'<script[^>]*id="id_{field}_mapwidget_options"[^>]*>(.*?)</script>',
        response.content.decode(),
        re.DOTALL,
    )
    options = json.loads(script.group(1))
    return (options["default_lon"], options["default_lat"]), options["default_zoom"]


def test_empty_maps_centred_on_airport(admin_client):
    airport = Airport.objects.create(
        site_no="17082.12",
        ident="TTA",
        name="Raleigh Exec",
        location=Point(-79.1013, 35.5824, srid=4326),
    )

    response = admin_client.get(
        reverse("admin:airports_airport_change", args=[airport.pk])
    )

    for field in ("boundary", "ramp"):
        assert map_options(response, field) == ((-79.1013, 35.5824), MAP_ZOOM)


@pytest.mark.parametrize(
    "url", ["admin:personal_rampmark_add", "admin:personal_addedplace_add"]
)
def test_empty_maps_without_an_airport_start_at_default(admin_client, url):
    response = admin_client.get(reverse(url))

    assert map_options(response, "location") == (DEFAULT_MAP_CENTRE, MAP_ZOOM)
