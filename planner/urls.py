from django.urls import path, re_path

from . import views

urlpatterns = [
    re_path(r"^api/trip/?$", views.TripView.as_view(), name="trip"),
    path("", views.trip_map, name="map"),
]
