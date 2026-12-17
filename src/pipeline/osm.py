"""Airport boundaries and ramps from OpenStreetMap, via Overture Maps' base theme.

Overture republishes OSM's aeroway features with their polygons already assembled. An
aerodrome polygon becomes an airport's boundary; aprons inside it become its ramp. OSM
terminals aren't used: Overture's buildings theme doesn't say which buildings are terminals.
"""

import math
from collections import defaultdict
from dataclasses import dataclass

from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.db import transaction

from airports.geometry import local_srs, to_local
from airports.models import Airport

from . import overture
from .progress import Reporter

# Overture infrastructure classes (subtype "airport") for aeroway=aerodrome
AERODROME_CLASSES = (
    "airport",
    "airstrip",
    "international_airport",
    "military_airport",
    "municipal_airport",
    "private_airport",
    "regional_airport",
    "seaplane_airport",
)
ID_TAGS = ("faa", "icao", "faa_lid", "ref")
NEAR_M = 2500
CELL_DEG = 0.1
FETCH_ROWS = 1000


@dataclass
class Aeroway:
    osm_id: str  # e.g. "way/123"
    kind: str  # "aerodrome" or "apron"
    tags: dict
    geometry: GEOSGeometry

    @property
    def idents(self):
        """Identifiers the OSM tags give this aerodrome, e.g. {"TTA", "KTTA"}."""
        return {
            value.strip()
            for tag in ID_TAGS
            for value in self.tags.get(tag, "").split(";")
            if value.strip()
        }


def osm_id(record_id):
    """Overture's OSM record ID ("w123@5": way 123, version 5) as "way/123"."""
    kind = {"n": "node", "w": "way", "r": "relation"}[record_id[0]]
    return f"{kind}/{record_id[1:].split('@')[0]}"


def fetch_aeroways(con, release, progress=None):
    """US aerodrome and apron polygons from an Overture release."""
    progress = progress or Reporter()
    classes = ", ".join(f"'{c}'" for c in (*AERODROME_CLASSES, "apron"))
    cursor = con.execute(f"""
        SELECT class, sources[1].record_id, source_tags, ST_AsWKB(geometry)
        FROM read_parquet('{overture.path(release, "base", "infrastructure")}')
        WHERE subtype = 'airport' AND class IN ({classes})
          AND ST_GeometryType(geometry) IN ('POLYGON', 'MULTIPOLYGON')
          AND ({overture.us_bbox_filter()})
    """)
    stage = progress.stage("OSM: Overture", unit="aeroways read", every=FETCH_ROWS)
    aeroways = []
    while rows := cursor.fetchmany(FETCH_ROWS):
        aeroways.extend(
            Aeroway(
                osm_id=osm_id(record_id),
                kind="apron" if cls == "apron" else "aerodrome",
                tags=dict(tags or {}),
                geometry=_clean(GEOSGeometry(memoryview(bytes(wkb)), srid=4326)),
            )
            for cls, record_id, tags, wkb in rows
        )
        stage.advance(len(rows))
    return aeroways


def _clean(geom):
    return geom if geom.valid else geom.buffer(0)


def _multipolygon(geom):
    if geom is None or geom.empty:
        return None
    if geom.geom_type == "Polygon":
        return MultiPolygon(geom, srid=geom.srid)
    if geom.geom_type == "MultiPolygon":
        return geom
    polygons = [g for g in geom if g.geom_type == "Polygon"]
    return MultiPolygon(*polygons, srid=geom.srid) if polygons else None


class GridIndex:
    """Finds aeroways near a point or an area by bucketing their extents into lat/lon
    cells."""

    def __init__(self, aeroways):
        self.cells = defaultdict(list)
        for aeroway in aeroways:
            for cell in self._cells(aeroway.geometry.extent):
                self.cells[cell].append(aeroway)

    @staticmethod
    def _cells(extent):
        xmin, ymin, xmax, ymax = extent
        for cx in range(math.floor(xmin / CELL_DEG), math.floor(xmax / CELL_DEG) + 1):
            for cy in range(
                math.floor(ymin / CELL_DEG), math.floor(ymax / CELL_DEG) + 1
            ):
                yield cx, cy

    def _lookup(self, cells):
        found = {}
        for cell in cells:
            for aeroway in self.cells.get(cell, ()):
                found[id(aeroway)] = aeroway
        return list(found.values())

    def near(self, point):
        """Aeroways in the point's cell and its neighbours (at least ~3.8 km away)."""
        d = CELL_DEG
        return self._lookup(
            self._cells((point.x - d, point.y - d, point.x + d, point.y + d))
        )

    def overlapping(self, geom):
        """Aeroways whose cells overlap the geometry's extent."""
        return self._lookup(self._cells(geom.extent))


def _airport_idents(airport):
    # FAA identifier, and the ICAO forms for the contiguous US (K) and the Pacific (P)
    return {airport.ident, f"K{airport.ident}", f"P{airport.ident}"}


def match_boundaries(airports, aerodromes, progress=None):
    """Map each airport's site number to its aerodrome, where one matches.

    In order: an aerodrome tagged with the airport's identifier; one containing the
    reference point; the nearest within 2.5 km. Aerodromes tagged for a different airport
    are only matched by their tags.
    """
    by_ident = defaultdict(list)
    for aerodrome in aerodromes:
        for ident in aerodrome.idents:
            by_ident[ident].append(aerodrome)
    index = GridIndex(aerodromes)
    progress = progress or Reporter()
    stage = progress.stage(
        "OSM: matching boundaries", total=len(airports), unit="airports"
    )

    matches = {}
    for airport in airports:
        stage.advance()
        idents = _airport_idents(airport)
        point = airport.location
        tagged = [a for ident in idents for a in by_ident.get(ident, ())]
        if tagged:
            matches[airport.site_no] = min(
                tagged, key=lambda a: a.geometry.distance(point)
            )
            continue
        candidates = [a for a in index.near(point) if not a.idents]
        containing = [a for a in candidates if a.geometry.contains(point)]
        if containing:
            matches[airport.site_no] = min(containing, key=lambda a: a.geometry.area)
            continue
        if candidates:
            srs = local_srs(point)
            local_point = to_local(point, srs)
            distance, nearest = min(
                (
                    (to_local(a.geometry, srs).distance(local_point), a)
                    for a in candidates
                ),
                key=lambda pair: pair[0],
            )
            if distance <= NEAR_M:
                matches[airport.site_no] = nearest
    return matches


def ramp_for(boundary, apron_index):
    """The union of aprons intersecting `boundary`, as a MultiPolygon, or None."""
    if boundary is None:
        return None
    aprons = [
        a.geometry
        for a in apron_index.overlapping(boundary)
        if a.geometry.intersects(boundary)
    ]
    if not aprons:
        return None
    union = aprons[0]
    for geom in aprons[1:]:
        union = union.union(geom)
    return _multipolygon(union)


@dataclass
class LoadResult:
    release: str
    airports: int
    with_boundary: int
    with_ramp: int


def load(release=None, con=None, progress=None):
    """Set every airport's boundary and ramp from an Overture release (default: the
    latest), clearing them where OSM no longer has one."""
    progress = progress or Reporter()
    con = con or overture.connect()
    release = release or overture.latest_release(con)
    progress.say(f"OSM: reading aerodromes and aprons from Overture {release}")
    aeroways = fetch_aeroways(con, release, progress)
    return apply(aeroways, release, progress)


@transaction.atomic
def apply(aeroways, release="", progress=None):
    aerodromes = [a for a in aeroways if a.kind == "aerodrome"]
    apron_index = GridIndex([a for a in aeroways if a.kind == "apron"])
    airports = list(Airport.objects.only("site_no", "ident", "location"))
    matches = match_boundaries(airports, aerodromes, progress)

    for airport in airports:
        match = matches.get(airport.site_no)
        airport.boundary = _multipolygon(match.geometry) if match else None
        airport.ramp = ramp_for(airport.boundary, apron_index)
    Airport.objects.bulk_update(airports, ("boundary", "ramp"), batch_size=500)

    return LoadResult(
        release=release,
        airports=len(airports),
        with_boundary=sum(a.boundary is not None for a in airports),
        with_ramp=sum(a.ramp is not None for a in airports),
    )
