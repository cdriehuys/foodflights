"""Food places near airports, from Overture Maps (main source) and OpenStreetMap.

Overture `food_and_drink` places are read with DuckDB. OSM restaurants, cafes, fast food,
bars and pubs come from the Overpass API, since Overture doesn't republish OSM places
(ADR 0005). A place found in both sources becomes one place with both IDs. Overture places
below OVERTURE_MIN_CONFIDENCE are dropped unless OSM has them too.

Each place is assigned to the nearest airport whose on-field area is within NEARBY_M.
The classify step then classifies it relative to that airport; until then it is blank.
"""

import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, replace

from django.conf import settings
from django.contrib.gis.geos import GEOSGeometry, Point
from django.db import transaction
from django.db.models import Q

from airports.geometry import local_srs, to_local
from airports.models import Airport
from places.models import Place

from . import overture
from .progress import Reporter

FOOD_AMENITIES = ("restaurant", "cafe", "fast_food", "bar", "pub")
FAST_FOOD_CATEGORIES = {"fast_food_restaurant"}  # Overture basic_category
OVERTURE_MIN_CONFIDENCE = 0.5
SAME_NAME_M = 150  # places with the same name this close are one place
SAME_PLACE_M = 15  # places this close are one place, whatever their names
CELL_DEG = 0.1  # grid cell for finding airports near a place
MERGE_CELL_DEG = 0.01  # grid cell for merging; neighbours cover > SAME_NAME_M in the US
QUERY_CELL_DEG = 0.01  # grid cell for selecting Overture places near airports
FETCH_ROWS = 5000
REPORT_ROWS = 25_000

OVERPASS_BATCH = 200  # airports per query; each query has a ~40 s overhead
OVERPASS_ATTEMPTS = 5
OVERPASS_BACKOFF_S = 10.0  # doubled after each failed attempt
OVERPASS_PAUSE_S = 1.0  # between queries
OVERPASS_TIMEOUT_S = 180
RETRY_STATUSES = {429, 500, 502, 503, 504}

M_PER_DEG_LAT = 111_320


class OverpassError(RuntimeError):
    pass


@dataclass
class Candidate:
    name: str
    location: Point
    overture_id: str | None = None
    osm_id: str | None = None
    category: str = ""
    is_fast_food: bool = False
    opening_hours: str = ""
    overture_confidence: float | None = None
    airport: Airport | None = None


@dataclass
class SearchArea:
    airport: Airport
    on_field: GEOSGeometry
    box: tuple  # (xmin, ymin, xmax, ymax): on_field's extent widened by NEARBY_M

    def covers(self, point):
        xmin, ymin, xmax, ymax = self.box
        return xmin <= point.x <= xmax and ymin <= point.y <= ymax


def search_areas(airports):
    """Where to look for each airport's places: within NEARBY_M of its on-field area."""
    areas = []
    for airport in airports:
        on_field = airport.on_field_area()
        xmin, ymin, xmax, ymax = on_field.extent
        pad_y = settings.NEARBY_M / M_PER_DEG_LAT
        pad_x = settings.NEARBY_M / (
            M_PER_DEG_LAT * math.cos(math.radians(max(abs(ymin), abs(ymax))))
        )
        box = (
            max(xmin - pad_x, -180.0),
            ymin - pad_y,
            min(xmax + pad_x, 180.0),
            ymax + pad_y,
        )
        areas.append(SearchArea(airport, on_field, box))
    return areas


def _cells(box, size):
    xmin, ymin, xmax, ymax = box
    for cx in range(math.floor(xmin / size), math.floor(xmax / size) + 1):
        for cy in range(math.floor(ymin / size), math.floor(ymax / size) + 1):
            yield cx, cy


def _cell(point, size):
    return math.floor(point.x / size), math.floor(point.y / size)


# Overture


def fetch_overture(con, release, areas, progress):
    """Open Overture food_and_drink places in grid cells that the search areas touch."""
    cells = {cell for area in areas for cell in _cells(area.box, QUERY_CELL_DEG)}
    xs, ys = zip(*cells) if cells else ((), ())
    con.execute(
        "CREATE OR REPLACE TEMP TABLE search_cells AS "
        "SELECT unnest($1::INTEGER[]) AS cx, unnest($2::INTEGER[]) AS cy",
        [list(xs), list(ys)],
    )
    cursor = con.execute(f"""
        SELECT p.id, p.names.primary, p.basic_category, p.confidence,
               ST_AsWKB(p.geometry)
        FROM read_parquet('{overture.path(release, "places", "place")}') p
        JOIN search_cells c
          ON c.cx = floor(p.bbox.xmin / {QUERY_CELL_DEG})::INTEGER
         AND c.cy = floor(p.bbox.ymin / {QUERY_CELL_DEG})::INTEGER
        WHERE p.taxonomy.hierarchy[1] = 'food_and_drink'
          AND (p.operating_status IS NULL OR p.operating_status = 'open')
          AND ({overture.us_bbox_filter().replace("bbox.", "p.bbox.")})
    """)
    stage = progress.stage("Places: Overture", unit="places read", every=REPORT_ROWS)
    places = []
    while rows := cursor.fetchmany(FETCH_ROWS):
        places.extend(c for c in map(overture_candidate, rows) if c)
        stage.advance(len(rows))
    return places


def overture_candidate(row):
    id_, name, category, confidence, wkb = row
    name = (name or "").strip()
    if not name:
        return None
    return Candidate(
        name=name,
        location=GEOSGeometry(memoryview(bytes(wkb)), srid=4326),
        overture_id=id_,
        category=category or "",
        is_fast_food=category in FAST_FOOD_CATEGORIES,
        overture_confidence=confidence,
    )


# OpenStreetMap


def overpass_query(boxes):
    amenities = "|".join(FOOD_AMENITIES)
    statements = "".join(
        f'nwr[amenity~"^({amenities})$"]({ymin:.5f},{xmin:.5f},{ymax:.5f},{xmax:.5f});'
        for xmin, ymin, xmax, ymax in boxes
    )
    return f"[out:json][timeout:{OVERPASS_TIMEOUT_S}];({statements});out center tags;"


def parse_overpass(data):
    """Candidates from an Overpass JSON response, skipping unnamed places."""
    places = []
    for el in data.get("elements", ()):
        tags = el.get("tags", {})
        name = tags.get("name", "").strip()
        point = el if el["type"] == "node" else el.get("center")
        if not name or not point:
            continue
        amenity = tags.get("amenity", "")
        places.append(
            Candidate(
                name=name,
                location=Point(point["lon"], point["lat"], srid=4326),
                osm_id=f"{el['type']}/{el['id']}",
                category=amenity,
                is_fast_food=amenity == "fast_food",
                opening_hours=tags.get("opening_hours", "").strip()[:256],
            )
        )
    return places


def overpass(query, opener=urllib.request.urlopen, sleep=time.sleep, progress=None):
    """POST a query to Overpass, retrying when it's busy or times out."""
    progress = progress or Reporter()
    request = urllib.request.Request(
        settings.OVERPASS_URL,
        data=urllib.parse.urlencode({"data": query}).encode(),
        headers={"User-Agent": "foodflights"},
    )
    error = None
    for attempt in range(OVERPASS_ATTEMPTS):
        if attempt:
            delay = OVERPASS_BACKOFF_S * 2 ** (attempt - 1)
            progress.say(
                f"Places: Overpass failed ({error[:100]}); retrying in {delay:.0f} s"
            )
            sleep(delay)
        try:
            with opener(request, timeout=OVERPASS_TIMEOUT_S + 60) as response:
                data = json.load(response)
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_STATUSES:
                raise OverpassError(f"Overpass returned HTTP {e.code}") from e
            error = f"HTTP {e.code}"
            continue
        except (urllib.error.URLError, TimeoutError) as e:
            error = str(e)
            continue
        # A query that runs out of time or memory still returns 200, with a remark
        remark = data.get("remark", "")
        if "runtime error" in remark:
            error = remark
            continue
        return data
    raise OverpassError(f"Overpass failed {OVERPASS_ATTEMPTS} times; last: {error}")


def fetch_osm(areas, progress, opener=urllib.request.urlopen, sleep=time.sleep):
    """OSM food places in the search areas, querying Overpass a batch of airports at a
    time."""
    boxes = sorted(
        (a.box for a in areas),
        key=lambda b: (math.floor(b[1]), math.floor(b[0]), b[0]),
    )
    batches = [
        boxes[i : i + OVERPASS_BATCH] for i in range(0, len(boxes), OVERPASS_BATCH)
    ]
    stage = progress.stage("Places: Overpass", total=len(batches), unit="batches")
    places = {}
    for i, batch in enumerate(batches):
        if i:
            sleep(OVERPASS_PAUSE_S)
        data = overpass(
            overpass_query(batch), opener=opener, sleep=sleep, progress=progress
        )
        for place in parse_overpass(data):
            places[place.osm_id] = place
        xmin, ymin, _, _ = batch[-1]
        stage.advance(detail=f"last near {ymin:.1f}, {xmin:.1f}")
    return list(places.values())


# Merging and filtering


def norm(name):
    return re.sub(r"[^a-z0-9]", "", name.lower().replace("&", "and"))


def meters_between(a, b):
    lat1, lat2 = math.radians(a.y), math.radians(b.y)
    dlat, dlon = lat2 - lat1, math.radians(b.x - a.x)
    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )
    return 2 * 6_371_008.8 * math.asin(math.sqrt(h))


def _same_place(a, b, distance):
    if distance < SAME_PLACE_M:
        return True
    name = norm(a.name)
    return bool(name) and name == norm(b.name) and distance < SAME_NAME_M


def merge(overture_places, osm_places, progress):
    """Combine places present in both sources: an OSM place and an Overture place with the
    same name within SAME_NAME_M, or any names within SAME_PLACE_M. Each place joins at
    most one other, closest pairs first."""
    index = defaultdict(list)
    for i, place in enumerate(overture_places):
        index[_cell(place.location, MERGE_CELL_DEG)].append(i)

    pairs = []  # (distance, OSM index, Overture index)
    stage = progress.stage("Places: merging", total=len(osm_places), unit="OSM places")
    for j, osm_place in enumerate(osm_places):
        cx, cy = _cell(osm_place.location, MERGE_CELL_DEG)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in index.get((cx + dx, cy + dy), ()):
                    other = overture_places[i]
                    distance = meters_between(osm_place.location, other.location)
                    if _same_place(osm_place, other, distance):
                        pairs.append((distance, j, i))
        stage.advance()

    matched = {}  # Overture index -> merged candidate
    used_osm = set()
    for _, j, i in sorted(pairs):
        if i in matched or j in used_osm:
            continue
        ov, osm_place = overture_places[i], osm_places[j]
        matched[i] = replace(
            ov,
            osm_id=osm_place.osm_id,
            name=osm_place.name,
            location=osm_place.location,
            category=ov.category or osm_place.category,
            is_fast_food=ov.is_fast_food or osm_place.is_fast_food,
            opening_hours=osm_place.opening_hours,
        )
        used_osm.add(j)

    return [matched.get(i, place) for i, place in enumerate(overture_places)] + [
        p for j, p in enumerate(osm_places) if j not in used_osm
    ]


def drop_low_confidence(places):
    """Places OSM has, and Overture-only places at or above OVERTURE_MIN_CONFIDENCE."""
    return [
        p
        for p in places
        if p.osm_id or (p.overture_confidence or 0) >= OVERTURE_MIN_CONFIDENCE
    ]


def assign_airports(places, areas, progress):
    """Set each place's airport to the nearest whose on-field area is within NEARBY_M,
    and return the places that have one."""
    index = defaultdict(list)
    for area in areas:
        for cell in _cells(area.box, CELL_DEG):
            index[cell].append(area)

    assigned = []
    stage = progress.stage(
        "Places: assigning airports", total=len(places), unit="places"
    )
    for place in places:
        point = place.location
        nearby = [a for a in index.get(_cell(point, CELL_DEG), ()) if a.covers(point)]
        best = None
        for area in nearby:
            if area.on_field.contains(point):
                distance = 0.0
            else:
                srs = local_srs(point)
                distance = to_local(area.on_field, srs).distance(Point(0, 0))
            if distance <= settings.NEARBY_M and (best is None or distance < best[0]):
                best = (distance, area.airport)
        if best:
            place.airport = best[1]
            assigned.append(place)
        stage.advance()
    return assigned


# Saving


@dataclass
class LoadResult:
    release: str = ""
    overture: int = 0
    osm: int = 0
    merged: int = 0
    dropped_low_confidence: int = 0
    out_of_range: int = 0
    created: int = 0
    updated: int = 0
    deleted: int = 0

    @property
    def places(self):
        return self.created + self.updated


SOURCE_FIELDS = ("overture_id", "osm_id")
DATA_FIELDS = (
    "name",
    "location",
    "category",
    "is_fast_food",
    "opening_hours",
    "overture_confidence",
    "airport",
    "classification",
    "ramp_distance_m",
)


@transaction.atomic
def apply(candidates, result=None):
    """Replace the pipeline's places with `candidates`, updating rows in place by source
    ID so that personal data linked to them stays linked (ADR 0003). Places added by hand
    (no source IDs) are left alone."""
    result = result or LoadResult()
    existing = list(
        Place.objects.filter(Q(overture_id__isnull=False) | Q(osm_id__isnull=False))
    )
    by_overture = {p.overture_id: p for p in existing if p.overture_id}
    by_osm = {p.osm_id: p for p in existing if p.osm_id}

    kept = {}  # pk -> (place, candidate)
    new = []
    for c in candidates:
        rows = (
            by_overture.get(c.overture_id) if c.overture_id else None,
            by_osm.get(c.osm_id) if c.osm_id else None,
        )
        row = next((r for r in rows if r is not None and r.pk not in kept), None)
        if row:
            kept[row.pk] = (row, c)
        else:
            new.append(c)

    # Delete first, and clear source IDs that move between rows, so that no statement
    # puts one ID on two rows
    stale = [p.pk for p in existing if p.pk not in kept]
    Place.objects.filter(pk__in=stale).delete()
    moving = [
        p
        for p, c in kept.values()
        if (p.overture_id, p.osm_id) != (c.overture_id, c.osm_id)
    ]
    for p in moving:
        p.overture_id = p.osm_id = None
    Place.objects.bulk_update(moving, SOURCE_FIELDS, batch_size=1000)

    rows = []
    for p, c in kept.values():
        if p.airport_id != c.airport.pk:
            p.classification = ""
            p.ramp_distance_m = None
        _fill(p, c)
        rows.append(p)
    Place.objects.bulk_update(rows, (*SOURCE_FIELDS, *DATA_FIELDS), batch_size=1000)
    Place.objects.bulk_create(
        (_fill(Place(classification=""), c) for c in new), batch_size=1000
    )

    result.created = len(new)
    result.updated = len(rows)
    result.deleted = len(stale)
    return result


def _fill(place, c):
    place.overture_id = c.overture_id
    place.osm_id = c.osm_id
    place.name = c.name[:256]
    place.location = c.location
    place.category = c.category[:64]
    place.is_fast_food = c.is_fast_food
    place.opening_hours = c.opening_hours
    place.overture_confidence = c.overture_confidence
    place.airport = c.airport
    return place


def load(release=None, con=None, progress=None, opener=urllib.request.urlopen):
    """Rebuild the pipeline's places from an Overture release (default: the latest) and
    OSM, for every airport."""
    progress = progress or Reporter()
    airports = list(Airport.objects.only("site_no", "ident", "location", "boundary"))
    areas = search_areas(airports)

    con = con or overture.connect()
    release = release or overture.latest_release(con)
    progress.say(f"Places: reading Overture {release} near {len(areas):,} airports")
    overture_places = fetch_overture(con, release, areas, progress)
    progress.say("Places: querying Overpass")
    osm_places = fetch_osm(areas, progress, opener=opener)

    merged = merge(overture_places, osm_places, progress)
    confident = drop_low_confidence(merged)
    assigned = assign_airports(confident, areas, progress)

    result = LoadResult(
        release=release,
        overture=len(overture_places),
        osm=len(osm_places),
        merged=sum(bool(p.overture_id and p.osm_id) for p in merged),
        dropped_low_confidence=len(merged) - len(confident),
        out_of_range=len(confident) - len(assigned),
    )
    progress.say(f"Places: saving {len(assigned):,} places")
    return apply(assigned, result)
