from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from .models import Place


@admin.register(Place)
class PlaceAdmin(GISModelAdmin):
    list_display = (
        "name",
        "airport",
        "classification",
        "category",
        "is_fast_food",
        "ramp_distance_m",
    )
    list_filter = ("classification", "is_fast_food")
    search_fields = ("name", "airport__ident")
    autocomplete_fields = ("airport",)
