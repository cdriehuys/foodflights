from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from .models import AddedPlace, AirportNote, PlaceCorrection, PlaceNote, RampMark, Visit

SNAPSHOT_FIELDS = ("overture_id", "osm_id", "place_name", "place_location")


class MatchedFilter(admin.SimpleListFilter):
    title = "matched"
    parameter_name = "matched"

    def lookups(self, request, model_admin):
        return (("yes", "Matched"), ("no", "Unmatched"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(place__isnull=False)
        if self.value() == "no":
            return queryset.filter(place__isnull=True)
        return queryset


class PlaceReferenceAdmin(admin.ModelAdmin):
    """Pick the place; its snapshot is filled in on save."""

    autocomplete_fields = ("place",)
    readonly_fields = SNAPSHOT_FIELDS
    search_fields = ("place_name",)

    @admin.display(boolean=True, description="matched")
    def matched(self, obj):
        return obj.is_matched


@admin.register(AirportNote)
class AirportNoteAdmin(admin.ModelAdmin):
    list_display = ("airport", "text", "updated_at")
    search_fields = ("airport__ident", "text")
    autocomplete_fields = ("airport",)


@admin.register(PlaceNote)
class PlaceNoteAdmin(PlaceReferenceAdmin):
    list_display = ("place_name", "matched", "text", "updated_at")
    list_filter = (MatchedFilter,)
    search_fields = ("place_name", "text")


@admin.register(Visit)
class VisitAdmin(PlaceReferenceAdmin):
    list_display = ("airport", "date", "place_name")
    list_filter = ("date",)
    search_fields = ("airport__ident", "place_name", "note")
    autocomplete_fields = ("airport", "place")
    date_hierarchy = "date"


@admin.register(PlaceCorrection)
class PlaceCorrectionAdmin(PlaceReferenceAdmin):
    list_display = (
        "place_name",
        "matched",
        "hidden_reason",
        "classification",
        "category",
        "is_fast_food",
    )
    list_filter = (MatchedFilter, "hidden_reason", "classification")


@admin.register(AddedPlace)
class AddedPlaceAdmin(GISModelAdmin):
    list_display = ("name", "airport", "classification", "category")
    search_fields = ("name", "airport__ident")
    autocomplete_fields = ("airport",)


@admin.register(RampMark)
class RampMarkAdmin(GISModelAdmin):
    list_display = ("airport", "updated_at")
    search_fields = ("airport__ident",)
    autocomplete_fields = ("airport",)
