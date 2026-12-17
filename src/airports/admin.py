from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from places.models import Place

from .models import Airport, Runway

MAP_ZOOM = 14  # shows a small airport and its surroundings
# Where empty maps start when there's no airport to centre on: KFFA (First Flight)
DEFAULT_MAP_CENTRE = (-75.6716, 36.0176)


class MapAdmin(GISModelAdmin):
    """An admin whose empty maps start at DEFAULT_MAP_CENTRE rather than the widget's
    default (eastern France)."""

    @property
    def gis_widget_kwargs(self):
        # A new dict each time: the widget writes its defaults into the attrs it's given
        return {
            "attrs": {
                "default_lon": DEFAULT_MAP_CENTRE[0],
                "default_lat": DEFAULT_MAP_CENTRE[1],
                "default_zoom": MAP_ZOOM,
            }
        }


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
class AirportAdmin(MapAdmin):
    list_display = ("ident", "name", "city", "state")
    list_filter = ("state",)
    search_fields = ("ident", "name", "city")
    inlines = (RunwayInline, PlaceInline)

    def get_form(self, request, obj=None, **kwargs):
        """Centre an airport's empty boundary and ramp maps on the airport."""
        form = super().get_form(request, obj, **kwargs)
        if obj is not None:
            for name in ("boundary", "ramp"):
                field = form.base_fields.get(name)
                if field is not None:
                    field.widget.attrs.update(
                        default_lon=obj.location.x,
                        default_lat=obj.location.y,
                        default_zoom=MAP_ZOOM,
                    )
        return form
