"""Airports and points near KTTA for pipeline tests."""

import math

from django.contrib.gis.geos import Point

from airports.models import Airport

TTA = Point(-79.1013, 35.5824, srid=4326)
# ~0.001° is ~90-110 m here


def at(dx_m=0, dy_m=0, origin=TTA):
    """A point dx_m east and dy_m north of `origin`."""
    return Point(
        origin.x + dx_m / (111_320 * math.cos(math.radians(origin.y))),
        origin.y + dy_m / 111_320,
        srid=4326,
    )


def airport(ident="TTA", location=TTA, boundary=None, save=False, **kwargs):
    a = Airport(
        site_no=f"site-{ident}",
        ident=ident,
        name=ident,
        location=location,
        boundary=boundary,
        **kwargs,
    )
    if save:
        a.save()
    return a
