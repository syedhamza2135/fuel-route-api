from django.urls import include, path
from django.views.generic import RedirectView

from planner.api.views import docs, health
from planner.web import views

urlpatterns = [
    path("", views.trip_page, name="trip-page"),
    path("trip.svg", views.trip_image, name="trip-image"),
    path("driver", RedirectView.as_view(url="/#syed", permanent=True)),
    path("api", RedirectView.as_view(pattern_name="docs")),
    path("api/docs", docs, name="docs"),
    path("api/v1/", include("planner.api.urls")),
    path("healthz", health, name="health"),
]

handler400 = "planner.api.problems.bad_request"
handler404 = "planner.api.problems.not_found"
handler500 = "planner.api.problems.server_error"
