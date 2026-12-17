"""My notes, visits and corrections: the only data that can't be regenerated.

Airports and places are pipeline output, rebuilt every FAA cycle, so nothing here cascades
from them. Airports are referenced by FAA site number, which is stable across cycles.
Places are referenced by their current row plus a snapshot of their source IDs, name and
location, which the pipeline uses to re-link them after a rebuild.
"""

from django.contrib.gis.db import models
from django.core.exceptions import ValidationError

from places.models import Place


def airport_field(field_class=models.ForeignKey):
    """A reference to an airport by FAA site number that survives the airport's row being
    deleted and re-imported."""
    return field_class(
        "airports.Airport",
        to_field="site_no",
        db_constraint=False,
        on_delete=models.DO_NOTHING,
        related_name="+",
    )


class PlaceReference(models.Model):
    """A reference to a place that survives the place being rebuilt."""

    place = models.ForeignKey(
        Place,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="%(class)ss",
        help_text="The current match. Empty means the place no longer matches.",
    )
    overture_id = models.CharField(max_length=64, null=True, blank=True)
    osm_id = models.CharField(max_length=32, null=True, blank=True)
    place_name = models.CharField(max_length=256, blank=True)
    place_location = models.PointField(geography=True, null=True, blank=True)

    class Meta:
        abstract = True

    @property
    def is_matched(self):
        return self.place_id is not None

    @property
    def needs_review(self):
        """Whether the reference names a place that no longer matches one."""
        return self.place_id is None and self.has_place_reference()

    def has_place_reference(self):
        return bool(
            self.place_id
            or self.overture_id
            or self.osm_id
            or (self.place_name and self.place_location)
        )

    def require_place_reference(self):
        if not self.has_place_reference():
            raise ValidationError("Choose a place.")

    def copy_snapshot(self, place):
        """Point at `place` and copy its source IDs, name and location."""
        self.place = place
        self.overture_id = place.overture_id
        self.osm_id = place.osm_id
        self.place_name = place.name
        self.place_location = place.location

    def save(self, *args, **kwargs):
        if self.place is not None:
            self.copy_snapshot(self.place)
        super().save(*args, **kwargs)


class PlaceOverrides(models.Model):
    """Changes to a place's pipeline data. Blank or empty fields keep the pipeline's
    value."""

    class HiddenReason(models.TextChoices):
        NONEXISTENT = "nonexistent", "Doesn't exist"
        CLOSED = "closed", "Closed"
        NOT_WORTH_IT = "not_worth_it", "Not worth it"

    hidden_reason = models.CharField(
        max_length=16,
        choices=HiddenReason,
        blank=True,
        help_text="Hide the place. Blank keeps it shown.",
    )
    classification = models.CharField(
        max_length=16, choices=Place.Classification, blank=True
    )
    category = models.CharField(max_length=64, blank=True)
    is_fast_food = models.BooleanField(null=True, blank=True)

    class Meta:
        abstract = True


class AirportNote(models.Model):
    airport = airport_field()
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)

    def __str__(self):
        return f"Note on {self.airport_id}"


class PlaceNote(PlaceReference):
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)

    def __str__(self):
        return f"Note on {self.place_name}"

    def clean(self):
        self.require_place_reference()


class Visit(PlaceReference):
    """A visit to an airport, optionally naming the place I ate at."""

    airport = airport_field()
    date = models.DateField()
    note = models.TextField(blank=True)

    class Meta:
        ordering = ("-date",)

    def __str__(self):
        return f"{self.airport_id} on {self.date}"


class PlaceCorrection(PlaceReference, PlaceOverrides):
    """My current corrections to one place."""

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=("overture_id",),
                condition=models.Q(overture_id__isnull=False),
                name="unique_correction_per_overture_place",
            ),
            models.UniqueConstraint(
                fields=("osm_id",),
                condition=models.Q(osm_id__isnull=False),
                name="unique_correction_per_osm_place",
            ),
            models.UniqueConstraint(
                fields=("place",),
                condition=models.Q(place__isnull=False),
                name="unique_correction_per_place",
            ),
        )

    def __str__(self):
        return f"Correction to {self.place_name}"

    def clean(self):
        self.require_place_reference()


class AddedPlace(models.Model):
    """A place the open data missed. The pipeline keeps a place row for it, with no source
    IDs, through every rebuild."""

    airport = airport_field()
    place = models.OneToOneField(
        Place,
        null=True,
        blank=True,
        editable=False,
        on_delete=models.SET_NULL,
        related_name="added_place",
        help_text="The pipeline's row for it. Empty means its airport isn't imported.",
    )
    name = models.CharField(max_length=256)
    location = models.PointField(geography=True)
    category = models.CharField(max_length=64, blank=True)
    is_fast_food = models.BooleanField(default=False)
    classification = models.CharField(max_length=16, choices=Place.Classification)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    @property
    def needs_review(self):
        return self.place_id is None


class RampMark(models.Model):
    """Where an airport's ramp is, for airports whose OSM data has none or is wrong."""

    airport = airport_field(models.OneToOneField)
    location = models.PointField(geography=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Ramp at {self.airport_id}"
