import json
from urllib.parse import urlencode

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from airports.models import Airport

from .queries import (
    airports_with_food,
    best_classification,
    distance_nm,
    food_places,
    home_airport,
    with_distance_from_home,
)


def map_view(request):
    home = home_airport()
    lon, lat = home.location.coords if home else settings.DEFAULT_MAP_CENTRE
    return render(
        request,
        "web/map.html",
        {
            "map_options": {
                "centre": [lat, lon],
                "home": home.ident if home else None,
                "airports_url": reverse("web:airports_json"),
            }
        },
    )


def airports_json(request):
    airports = [
        {
            "ident": a.ident,
            "name": a.name,
            "city": a.city,
            "state": a.state,
            "lat": round(a.location.y, 5),
            "lon": round(a.location.x, 5),
            "best": best_classification(a),
            "on_field": a.on_field_count,
            "walkable": a.walkable_count,
            "airline": a.has_airline_service,
            "distance_nm": _round(distance_nm(a)),
            "url": reverse("web:airport_detail", args=[a.ident]),
        }
        for a in airports_with_food(home_airport())
    ]
    return JsonResponse({"airports": airports})


def airport_list(request):
    airports = list(airports_with_food(home_airport()))
    for a in airports:
        a.best = best_classification(a)
        a.distance_nm = distance_nm(a)
    return render(request, "web/list.html", {"airports": airports})


def airport_detail(request, ident):
    airport = get_object_or_404(
        with_distance_from_home(Airport.objects.all(), home_airport()),
        ident__iexact=ident,
    )
    airport.distance_nm = distance_nm(airport)
    places = list(food_places().filter(airport=airport))
    for p in places:
        p.link_out = _maps_search_url(p)
    return render(
        request,
        "web/airport_detail.html",
        {
            "airport": airport,
            "runways": airport.runways.all(),
            "places": places,
            "map_data": _detail_map_data(airport, places),
        },
    )


def _round(value):
    return None if value is None else round(value)


def _maps_search_url(place):
    """A Google Maps search for the place, to look up its hours and whether it's open."""
    query = f"{place.name} {place.location.y:.5f},{place.location.x:.5f}"
    return "https://www.google.com/maps/search/?" + urlencode(
        {"api": "1", "query": query}
    )


def _detail_map_data(airport, places):
    def geojson(geom):
        return json.loads(geom.geojson) if geom else None

    return {
        "airport": [airport.location.y, airport.location.x],
        "boundary": geojson(airport.boundary),
        "ramp": geojson(airport.ramp),
        "places": [
            {
                "name": p.name,
                "classification": p.effective_classification,
                "lat": p.location.y,
                "lon": p.location.x,
            }
            for p in places
        ],
    }
