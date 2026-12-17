from django.conf import settings
from django.contrib.gis.db import models
from django.contrib.postgres.fields import ArrayField

from .geometry import circle


class Airport(models.Model):
    """An airport from the FAA's NASR data, with its OpenStreetMap geometry when known.

    FAA codes are stored as they appear in NASR; interpreting them is left to the code that
    filters or classifies airports.
    """

    site_no = models.CharField(
        max_length=16,
        unique=True,
        help_text="FAA site number (SITE_NO), stable across NASR cycles.",
    )
    ident = models.CharField(
        max_length=8, unique=True, help_text="FAA location identifier (ARPT_ID)."
    )
    name = models.CharField(max_length=128)
    city = models.CharField(max_length=64, blank=True)
    state = models.CharField(max_length=2, blank=True)
    location = models.PointField(
        geography=True, help_text="FAA airport reference point."
    )
    fuel_types = ArrayField(
        models.CharField(max_length=16),
        blank=True,
        default=list,
        help_text="Fuel available (FUEL_TYPES), e.g. 100LL, A.",
    )
    far_139_type = models.CharField(
        max_length=16,
        blank=True,
        help_text="FAR 139 certification type (FAR_139_TYPE_CODE).",
    )
    boundary = models.MultiPolygonField(
        geography=True,
        null=True,
        blank=True,
        help_text="Aerodrome boundary from OpenStreetMap.",
    )
    ramp = models.MultiPolygonField(
        geography=True,
        null=True,
        blank=True,
        help_text="Aprons and terminals from OpenStreetMap.",
    )

    class Meta:
        ordering = ("ident",)

    def __str__(self):
        return f"{self.ident} ({self.name})"

    @property
    def has_airline_service(self):
        """Whether the airport is FAR 139 Class I (scheduled airline service).

        Terminal food at these airports is usually behind security.
        """
        return self.far_139_type.startswith("I ")

    def on_field_area(self):
        """The area counted as on the field: the OSM boundary, or, for airports without
        one, a circle of ON_FIELD_FALLBACK_M around the reference point."""
        if self.boundary:
            return self.boundary
        return circle(self.location, settings.ON_FIELD_FALLBACK_M)


class Runway(models.Model):
    airport = models.ForeignKey(
        Airport, on_delete=models.CASCADE, related_name="runways"
    )
    ident = models.CharField(max_length=16, help_text="Runway ID (RWY_ID), e.g. 03/21.")
    length_ft = models.PositiveIntegerField(null=True, blank=True)
    surface = models.CharField(
        max_length=32,
        blank=True,
        help_text="Surface type (SURFACE_TYPE_CODE), e.g. ASPH-TURF.",
    )
    condition = models.CharField(
        max_length=16,
        blank=True,
        help_text="Surface condition (COND), e.g. GOOD or POOR.",
    )

    class Meta:
        ordering = ("airport", "ident")
        constraints = (
            models.UniqueConstraint(
                fields=("airport", "ident"), name="unique_runway_per_airport"
            ),
        )

    def __str__(self):
        return f"{self.airport.ident} {self.ident}"
