from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from .models import Airport, Runway


class RunwayInline(admin.TabularInline):
    model = Runway
    extra = 0


@admin.register(Airport)
class AirportAdmin(GISModelAdmin):
    list_display = ("ident", "name", "city", "state")
    list_filter = ("state",)
    search_fields = ("ident", "name", "city")
    inlines = (RunwayInline,)
