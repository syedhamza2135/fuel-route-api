from urllib.parse import urlencode

from django.shortcuts import render
from django.urls import reverse
from rest_framework.response import Response
from rest_framework.views import APIView

from .errors import TripError
from .serializers import TripRequest
from .service import plan_trip


class TripView(APIView):
    """Cheapest fuel plan for a drive inside the USA.

    GET /api/trip/?start=Dallas, TX&finish=Houston, TX, or POST the same fields as JSON.
    """

    def get(self, request):
        return self._plan(request, request.query_params)

    def post(self, request):
        return self._plan(request, request.data)

    def _plan(self, request, data):
        query = TripRequest(data=data)
        if not query.is_valid():
            return Response({"error": "Check these fields.", "fields": query.errors}, status=400)
        try:
            trip = plan_trip(*_arguments(query.validated_data))
        except TripError as error:
            return Response({"error": error.message}, status=error.status)
        map_url = f"{reverse('map')}?{urlencode(query.validated_data)}"
        return Response({"map_url": request.build_absolute_uri(map_url), **trip})


def trip_map(request):
    """The same trip on a map. The route is cached, so this makes no new outside call."""
    trip, error = None, None
    if request.GET:
        query = TripRequest(data=request.GET)
        if query.is_valid():
            try:
                trip = plan_trip(*_arguments(query.validated_data))
            except TripError as problem:
                error = problem.message
        else:
            error = "Enter a start and a finish."
    return render(
        request,
        "planner/map.html",
        {
            "trip": trip,
            "error": error,
            "start": request.GET.get("start", ""),
            "finish": request.GET.get("finish", ""),
        },
    )


def _arguments(data):
    return data["start"], data["finish"], data["start_full"], data.get("stop_cost")
