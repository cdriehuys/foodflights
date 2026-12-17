"""Reapply my personal data (personal app) to the rebuilt places.

1. Each AddedPlace gets a place row with no source IDs, at its airport. If the airport
   isn't imported, it gets none and needs review. Rows with no source IDs that no
   AddedPlace owns are deleted.
2. Notes, visits and corrections are re-linked to places (ADR 0003). A reference whose
   place still exists keeps it, and its snapshot is refreshed. Any other reference is
   matched by Overture ID, then OSM ID, then the same name within SAME_NAME_M (closest
   first). One that doesn't match keeps its snapshot and needs review; it's never deleted.
   A place has at most one correction, so a correction never takes a place that already
   has one.

Corrections themselves aren't written into the place rows: `Place.objects.with_corrections()`
applies them when reading (ADR 0006).
"""

from dataclasses import dataclass, field

from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.measure import D
from django.db import transaction

from airports.models import Airport
from personal.models import AddedPlace, PlaceCorrection, PlaceNote, Visit
from places.models import Place

from . import classify
from .places import SAME_NAME_M, norm
from .progress import Reporter

SNAPSHOT_FIELDS = ("place", "overture_id", "osm_id", "place_name", "place_location")
REVIEW_LIMIT = 10


@dataclass
class RelinkResult:
    kept: int = 0
    relinked: int = 0
    unmatched: int = 0


@dataclass
class CorrectionsResult:
    added_places: int = 0
    notes: RelinkResult = field(default_factory=RelinkResult)
    visits: RelinkResult = field(default_factory=RelinkResult)
    corrections: RelinkResult = field(default_factory=RelinkResult)
    needs_review: list = field(default_factory=list)  # "name (kind)"


# Added places


def sync_added_place(added):
    """Create, update or delete `added`'s place row to match it, and reclassify its
    airport so the row gets its ramp distance. Returns the row, or None if the airport
    isn't imported."""
    airport = Airport.objects.filter(site_no=added.airport_id).first()
    place = Place.objects.filter(pk=added.place_id).first() if added.place_id else None
    if airport is None:
        if place is not None:
            place.delete()
        AddedPlace.objects.filter(pk=added.pk).update(place=None)
        added.place = None
        return None

    place = place or Place()
    place.overture_id = place.osm_id = None
    place.name = added.name
    place.location = added.location
    place.category = added.category
    place.is_fast_food = added.is_fast_food
    place.classification = added.classification
    place.airport = airport
    place.save()
    AddedPlace.objects.filter(pk=added.pk).update(place=place)
    added.place = place
    classify.classify(airports=[airport])
    return place


def sync_added_places():
    """Sync every AddedPlace and delete hand-made rows that none owns. Returns the
    AddedPlaces whose airport isn't imported."""
    missing = [a for a in AddedPlace.objects.all() if sync_added_place(a) is None]
    Place.objects.filter(
        overture_id__isnull=True, osm_id__isnull=True, added_place__isnull=True
    ).delete()
    return missing


# Re-linking


def find_place(ref, exclude=()):
    """The place `ref`'s snapshot describes, or None."""
    places = Place.objects.exclude(pk__in=exclude)
    for id_field in ("overture_id", "osm_id"):
        value = getattr(ref, id_field)
        if value:
            match = places.filter(**{id_field: value}).first()
            if match:
                return match
    name = norm(ref.place_name)
    if not name or ref.place_location is None:
        return None
    nearby = (
        places.filter(location__dwithin=(ref.place_location, D(m=SAME_NAME_M)))
        .annotate(distance=Distance("location", ref.place_location))
        .order_by("distance")
    )
    return next((p for p in nearby if norm(p.name) == name), None)


def relink(model, review, kind):
    """Re-link every reference of `model`, appending the ones that need review to
    `review`."""
    one_per_place = model is PlaceCorrection
    refs = list(model.objects.select_related("place").order_by("pk"))
    result = RelinkResult()
    taken = set()

    for ref in refs:
        if ref.place is not None:
            ref.copy_snapshot(ref.place)
            taken.add(ref.place.pk)
            result.kept += 1

    unmatched = []
    for ref in refs:
        if ref.place is not None or not ref.has_place_reference():
            continue
        place = find_place(ref, exclude=taken if one_per_place else ())
        if place is None:
            unmatched.append(ref)
            review.append(f"{ref.place_name or ref.osm_id or ref.overture_id} ({kind})")
            continue
        ref.copy_snapshot(place)
        taken.add(place.pk)
        result.relinked += 1
    result.unmatched = len(unmatched)

    if one_per_place:
        # A source ID now on a matched correction comes off the unmatched one holding it
        matched = [r for r in refs if r.place is not None]
        in_use = {r.overture_id for r in matched} | {r.osm_id for r in matched}
        for ref in unmatched:
            if ref.overture_id in in_use:
                ref.overture_id = None
            if ref.osm_id in in_use:
                ref.osm_id = None
        # Clear source IDs first so that no statement puts one ID on two rows
        cleared = [model(pk=r.pk, overture_id=None, osm_id=None) for r in refs]
        model.objects.bulk_update(cleared, ("overture_id", "osm_id"), batch_size=500)

    model.objects.bulk_update(refs, SNAPSHOT_FIELDS, batch_size=500)
    return result


@transaction.atomic
def apply(progress=None):
    """Sync added places and re-link notes, visits and corrections."""
    progress = progress or Reporter()
    progress.say("Corrections: syncing added places")
    missing = sync_added_places()
    review = [f"{a.name} (added place)" for a in missing]

    progress.say("Corrections: re-linking notes, visits and corrections")
    return CorrectionsResult(
        added_places=AddedPlace.objects.count() - len(missing),
        notes=relink(PlaceNote, review, "note"),
        visits=relink(Visit, review, "visit"),
        corrections=relink(PlaceCorrection, review, "correction"),
        needs_review=review,
    )
