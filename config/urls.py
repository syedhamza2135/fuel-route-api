from django.urls import include, path

from planner.api.views import docs, health
from planner.web import views

urlpatterns = [
    path("", views.trip_page, name="trip-page"),
    path("trip.svg", views.trip_image, name="trip-image"),
    path("driver", views.driver_page, name="driver"),
    path("api/docs", docs, name="docs"),
    path("api/v1/", include("planner.api.urls")),
    path("healthz", health),
]
