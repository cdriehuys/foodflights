from django.urls import path

from . import views

app_name = "web"

urlpatterns = [
    path("", views.map_view, name="map"),
    path("airports.json", views.airports_json, name="airports_json"),
    path("list/", views.airport_list, name="list"),
    path("airports/<str:ident>/", views.airport_detail, name="airport_detail"),
]
