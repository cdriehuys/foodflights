"""Classify each place relative to the airport it's assigned to.

- on-field: inside the airport's OSM boundary or, for airports without one, within
  ON_FIELD_FALLBACK_M of the FAA reference point (the area `Airport.on_field_area()`
  describes)
- walkable: within WALKABLE_M of the ramp
- nearby: any other place; the places step only keeps places within NEARBY_M of the
  on-field area

The ramp is my ramp mark (personal app) if I've set one, else the OSM aprons, else the
reference point. A ramp mark doesn't move the on-field area.

Every place gets its distance from the ramp. Places added by hand (no source IDs) keep the
class from their AddedPlace. Airline airports (FAR 139 Class I) aren't excluded: the result
counts their on-field and walkable places, whose food is usually behind security.

The work happens in one PostGIS UPDATE on geography columns, so distances are in metres on
the spheroid and re-running the step takes seconds.
"""

from dataclasses import dataclass

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Count, Q

from airports.models import Airport
from personal.models import RampMark
from places.models import Place

from .progress import Reporter

Classification = Place.Classification
# FAR_139_TYPE_CODE for Class I, as in Airport.has_airline_service
AIRLINE_PREFIX = "I "


@dataclass
class ClassifyResult:
    on_field: int = 0
    walkable: int = 0
    nearby: int = 0
    at_airline_airports: int = 0  # on-field or walkable

    @property
    def places(self):
        return self.on_field + self.walkable + self.nearby


def _update_sql(limit_airports):
    place, airport = Place._meta.db_table, Airport._meta.db_table
    ramp_mark = RampMark._meta.db_table
    distance = "ST_Distance(COALESCE(r.location, a.ramp, a.location), p.location)"
    sql = f"""
        UPDATE {place} p
        SET ramp_distance_m = round({distance}),
            classification = CASE
                WHEN p.overture_id IS NULL AND p.osm_id IS NULL THEN p.classification
                WHEN (a.boundary IS NOT NULL AND ST_Covers(a.boundary, p.location))
                  OR (a.boundary IS NULL AND ST_DWithin(a.location, p.location, %(fallback)s))
                THEN %(on_field)s
                WHEN {distance} <= %(walkable_m)s THEN %(walkable)s
                ELSE %(nearby)s
            END
        FROM {airport} a
        LEFT JOIN {ramp_mark} r ON r.airport_id = a.site_no
        WHERE p.airport_id = a.id
    """
    if limit_airports:
        sql += " AND a.id = ANY(%(airports)s)"
    return sql


@transaction.atomic
def classify(airports=None, progress=None):
    """Classify the pipeline's places at `airports` (default: every airport)."""
    progress = progress or Reporter()
    ids = None if airports is None else [a.pk for a in airports]
    progress.say("Classify: classifying places")
    with connection.cursor() as cursor:
        cursor.execute(
            _update_sql(ids is not None),
            {
                "fallback": settings.ON_FIELD_FALLBACK_M,
                "walkable_m": settings.WALKABLE_M,
                "on_field": Classification.ON_FIELD,
                "walkable": Classification.WALKABLE,
                "nearby": Classification.NEARBY,
                "airports": ids,
            },
        )

    pipeline_places = Place.objects.filter(
        Q(overture_id__isnull=False) | Q(osm_id__isnull=False)
    )
    if ids is not None:
        pipeline_places = pipeline_places.filter(airport__in=ids)
    close = Q(classification__in=(Classification.ON_FIELD, Classification.WALKABLE))
    counts = pipeline_places.aggregate(
        on_field=Count("pk", filter=Q(classification=Classification.ON_FIELD)),
        walkable=Count("pk", filter=Q(classification=Classification.WALKABLE)),
        nearby=Count("pk", filter=Q(classification=Classification.NEARBY)),
        at_airline_airports=Count(
            "pk",
            filter=close & Q(airport__far_139_type__startswith=AIRLINE_PREFIX),
        ),
    )
    return ClassifyResult(**counts)
