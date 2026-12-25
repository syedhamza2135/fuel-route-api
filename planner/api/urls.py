from django.urls import path
from drf_spectacular.views import SpectacularAPIView

from . import views

urlpatterns = [
    path("trip", views.TripView.as_view(), name="trip"),
    path("places", views.PlacesView.as_view(), name="places"),
    path("driver", views.DriverView.as_view(), name="driver-json"),
    path("schema", SpectacularAPIView.as_view(), name="schema"),
]
