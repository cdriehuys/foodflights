from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from places.models import Place

from .models import Airport, Runway


class RunwayInline(admin.TabularInline):
    model = Runway
    extra = 0


class PlaceInline(admin.TabularInline):
    """The airport's places, read-only; edit them from the place admin."""

    model = Place
    fields = ("name", "classification", "category", "is_fast_food", "ramp_distance_m")
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Airport)
class AirportAdmin(GISModelAdmin):
    list_display = ("ident", "name", "city", "state")
    list_filter = ("state",)
    search_fields = ("ident", "name", "city")
    inlines = (RunwayInline, PlaceInline)
