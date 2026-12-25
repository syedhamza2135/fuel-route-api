"""The API. What the docs page says about it is in schema.py."""

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from ..inputs import TripQuery
from ..places import suggest
from ..problems import TripProblem
from ..regions import region_at
from ..stations import price_list
from ..trip import Trip, TripRequest, plan_trip
from .geojson import as_geojson
from .problems import PROBLEM_JSON
from .serializers import PlaceSerializer, TripSerializer

BIGGEST_BODY = 16 * 1024  # bytes. A trip in JSON takes about 100.


class TripView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "trips"

    def get(self, request):
        answer = self.answer(plan(request.query_params))
        answer["Cache-Control"] = settings.CDN_CACHE
        return answer

    def post(self, request):
        if int(request.META.get("CONTENT_LENGTH") or 0) > BIGGEST_BODY:
            raise TripProblem("too_large", "The body is over 16 KB. A trip needs far less.", 413)
        return self.answer(plan(request.data))

    def answer(self, trip: Trip) -> Response:
        data = TripSerializer(trip, context={"request": self.request}).data
        return Response(data, headers={"Server-Timing": server_timing(trip)})


class TripGeoJsonView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "trips"

    def get(self, request):
        trip = plan(request.query_params)
        return Response(
            as_geojson(trip),
            content_type="application/geo+json",
            headers={"Server-Timing": server_timing(trip), "Cache-Control": settings.CDN_CACHE},
        )


def plan(data) -> Trip:
    query = TripQuery(data={} if data is None else data)  # None is what JSON's null turns into
    query.is_valid(raise_exception=True)
    return plan_trip(TripRequest(**query.validated_data))


def server_timing(trip: Trip) -> str:
    """Shows up in the browser's network panel."""
    outside = sum(ms for _, ms in trip.calls)
    calls = f'outside;desc="outside calls: {len(trip.calls)}";dur={outside}'
    return f"{calls}, plan;dur={max(trip.took_ms - outside, 0)}"


class PlacesView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "places"

    def get(self, request):
        towns = suggest(request.query_params.get("q", "")[:80])
        found = PlaceSerializer(towns, many=True).data
        return Response(found, headers={"Cache-Control": settings.CDN_CACHE})


def schema(request):
    """The OpenAPI document. Its generator is only loaded when somebody asks for it."""
    from .schema import schema_view

    return schema_view(request)


def docs(request):
    return render(request, "planner/docs.html")


def health(request):
    """Is the app up, and can it read its data? Asking also makes the next trip quicker."""
    try:
        stations = len(price_list().rows)
        region_at([(39.8, -98.6)])
    except TripProblem as problem:
        return JsonResponse(problem.as_dict(), status=problem.status, content_type=PROBLEM_JSON)
    return JsonResponse({"ok": True, "stations": stations})
