from urllib.parse import urlencode

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.urls import reverse
from django.utils.csp import CSP
from django.views.decorators.csp import csp_override
from drf_spectacular.utils import OpenApiParameter, extend_schema
from drf_spectacular.views import SpectacularSwaggerView
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from ..geometry import encode
from ..places import suggest
from ..trip import Ask, Trip, plan_trip
from ..web.driver import as_json
from .serializers import (
    DriverSerializer,
    PlaceSerializer,
    ProblemSerializer,
    TripQuery,
    TripSerializer,
)

# The CDN keeps an answer for a day, and may send the old one for a week while it gets a new one.
FOR_THE_CDN = "public, max-age=0, s-maxage=86400, stale-while-revalidate=604800"
CREDITS = (
    "Routes by OSRM from OpenStreetMap data, © OpenStreetMap contributors (ODbL), "
    "https://www.openstreetmap.org/copyright"
)
PROBLEMS = dict.fromkeys((400, 422, 429, 503), ProblemSerializer)


class TripView(APIView):
    """The cheapest fuel stops for a drive between two places in the USA."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "trips"

    @extend_schema(parameters=[TripQuery], responses={200: TripSerializer, **PROBLEMS})
    def get(self, request):
        response = self.plan(request, request.query_params)
        response["Cache-Control"] = FOR_THE_CDN
        return response

    @extend_schema(request=TripQuery, responses={200: TripSerializer, **PROBLEMS})
    def post(self, request):
        """The same, for callers who would rather send JSON."""
        return self.plan(request, request.data)

    def plan(self, request, data):
        query = TripQuery(data=data)
        query.is_valid(raise_exception=True)
        trip = plan_trip(Ask(**query.validated_data))
        return Response(
            TripSerializer(as_answer(trip, request)).data,
            headers={"Server-Timing": server_timing(trip)},
        )


def as_answer(trip: Trip, request) -> dict:
    query = "?" + urlencode(trip.ask.as_query())
    return {
        "start": trip.start,
        "finish": trip.finish,
        "distance_miles": trip.road.length,
        "total_fuel_cost": trip.cost,
        "total_gallons": trip.gallons,
        "average_price_paid": trip.price_paid,
        "average_price_on_route": trip.usual_price,
        "saved": trip.saved,
        "stops": trip.stops,
        "options": trip.options,
        "notes": trip.notes,
        "assumptions": {
            "range_miles": settings.TANK_MILES,
            "miles_per_gallon": settings.MILES_PER_GALLON,
            "start_gallons": trip.ask.start_gallons,
            "finish_gallons": trip.ask.left_at_finish,
            "reserve_miles": settings.RESERVE_MILES,
            "stop_cost": trip.ask.stop_cost,
        },
        "timing": {
            "total_ms": trip.took_ms,
            "outside_calls": [{"server": server, "ms": ms} for server, ms in trip.calls],
        },
        "map": {
            "page": request.build_absolute_uri(reverse("trip-page") + query),
            "image": request.build_absolute_uri(reverse("trip-image") + query),
        },
        "route": {"polyline": encode(trip.road.points)},
        "credits": CREDITS,
    }


def server_timing(trip: Trip) -> str:
    """Shows up in the browser's network panel."""
    outside = sum(ms for _, ms in trip.calls)
    calls = f'outside;desc="{len(trip.calls)} outside calls";dur={outside}'
    return f"{calls}, plan;dur={trip.took_ms - outside}"


class PlacesView(APIView):
    """Towns that start with what has been typed so far, biggest first."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "places"

    @extend_schema(
        parameters=[OpenApiParameter("q", str, required=True, description="`dal` or `dallas, t`")],
        responses=PlaceSerializer(many=True),
    )
    def get(self, request):
        found = PlaceSerializer(suggest(request.query_params.get("q", "")[:80]), many=True)
        return Response(found.data, headers={"Cache-Control": FOR_THE_CDN})


class DriverView(APIView):
    """Who made this."""

    @extend_schema(responses=DriverSerializer)
    def get(self, request):
        return Response(as_json(), headers={"Cache-Control": FOR_THE_CDN})


# Swagger's page comes with drf-spectacular. It starts itself with a script in the page.
SWAGGER = "https://cdn.jsdelivr.net/npm/"
docs = csp_override(
    settings.SECURE_CSP
    | {
        "script-src": [CSP.SELF, CSP.UNSAFE_INLINE, SWAGGER],
        "style-src": [CSP.SELF, CSP.UNSAFE_INLINE, SWAGGER],
        "img-src": [CSP.SELF, "data:", SWAGGER],
    }
)(SpectacularSwaggerView.as_view(url_name="schema"))


def health(request):
    """Is the app up, and can it read its data?"""
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM planner_station")
        (stations,) = cursor.fetchone()
    return JsonResponse({"ok": stations > 0, "stations": stations}, status=200 if stations else 503)
