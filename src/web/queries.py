"""What the front end shows. Until there are filters, the rules are fixed: food is a shown
place, on-field or walkable, that isn't fast food, and only airports with food appear."""

from django.conf import settings
from django.contrib.gis.db.models.functions import Distance
from django.db.models import (
    Case,
    Count,
    FloatField,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce

from airports.models import Airport
from places.models import Place

FOOD_CLASSIFICATIONS = (Place.Classification.ON_FIELD, Place.Classification.WALKABLE)

METRES_PER_NM = 1852


def food_places():
    """Places worth showing, with my corrections applied, on-field first and then by
    distance from the ramp."""
    return (
        Place.objects.shown()
        .filter(
            effective_classification__in=FOOD_CLASSIFICATIONS,
            effective_is_fast_food=False,
        )
        .order_by(
            Case(
                When(effective_classification=Place.Classification.ON_FIELD, then=0),
                default=1,
                output_field=IntegerField(),
            ),
            "ramp_distance_m",
            "name",
        )
    )


def home_airport():
    """The HOME_AIRPORT airport, or None if it isn't in the data."""
    return Airport.objects.filter(ident=settings.HOME_AIRPORT).first()


def with_distance_from_home(airports, home):
    """Annotate `distance_from_home` in metres; None without a home airport."""
    if home is None:
        return airports.annotate(distance_from_home=Value(None, FloatField()))
    return airports.annotate(distance_from_home=Distance("location", home.location))


def _food_count(classification):
    count = (
        food_places()
        .filter(airport=OuterRef("pk"), effective_classification=classification)
        .order_by()
        .values("airport")
        .annotate(n=Count("pk"))
        .values("n")
    )
    return Coalesce(Subquery(count), 0)


def airports_with_food(home):
    """Airports with at least one food place, nearest to `home` first, annotated with
    `on_field_count`, `walkable_count` and `distance_from_home`."""
    airports = (
        Airport.objects.annotate(
            on_field_count=_food_count(Place.Classification.ON_FIELD),
            walkable_count=_food_count(Place.Classification.WALKABLE),
        )
        .filter(Q(on_field_count__gt=0) | Q(walkable_count__gt=0))
        .only("ident", "name", "city", "state", "location", "far_139_type")
    )
    return with_distance_from_home(airports, home).order_by(
        "distance_from_home", "ident"
    )


def best_classification(airport):
    """The best class of food at an annotated airport: on-field if there is any."""
    if airport.on_field_count:
        return Place.Classification.ON_FIELD
    return Place.Classification.WALKABLE


def distance_nm(airport):
    if airport.distance_from_home is None:
        return None
    return airport.distance_from_home.m / METRES_PER_NM
