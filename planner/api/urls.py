from django.urls import path

from . import views

urlpatterns = [
    path("trip", views.TripView.as_view(), name="trip"),
    path("trip.geojson", views.TripGeoJsonView.as_view(), name="trip-geojson"),
    path("places", views.PlacesView.as_view(), name="places"),
    path("schema", views.schema, name="schema"),
]
