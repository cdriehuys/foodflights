from django.contrib.gis.db import models


class Place(models.Model):
    """A food place matched to an airport, from Overture Maps and/or OpenStreetMap.

    Each place belongs to one airport: when two airports are in range, the pipeline
    assigns the closest. Places I add by hand have no source IDs.
    """

    class Classification(models.TextChoices):
        ON_FIELD = "on_field", "On-field"
        WALKABLE = "walkable", "Walkable"
        NEARBY = "nearby", "Nearby"

    overture_id = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        help_text="Overture place id.",
    )
    osm_id = models.CharField(
        max_length=32,
        unique=True,
        null=True,
        blank=True,
        help_text="OpenStreetMap element, e.g. node/123 or way/456.",
    )
    name = models.CharField(max_length=256)
    location = models.PointField(geography=True)
    category = models.CharField(
        max_length=64,
        blank=True,
        help_text="Source category (Overture basic_category or OSM amenity).",
    )
    is_fast_food = models.BooleanField(
        default=False, help_text="Fast food is hidden by default."
    )
    opening_hours = models.CharField(
        max_length=256,
        blank=True,
        help_text="OSM opening_hours. Blank means the hours are unknown.",
    )
    overture_confidence = models.FloatField(null=True, blank=True)
    airport = models.ForeignKey(
        "airports.Airport", on_delete=models.CASCADE, related_name="places"
    )
    classification = models.CharField(
        max_length=16,
        choices=Classification,
        blank=True,
        help_text="Blank until the pipeline has classified the place.",
    )
    ramp_distance_m = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Distance from the ramp (or the airport reference point) in metres.",
    )

    class Meta:
        ordering = ("airport", "classification", "ramp_distance_m")

    def __str__(self):
        return self.name

    @property
    def hours_known(self):
        return bool(self.opening_hours)
