"""What the docs page says about the API. Nothing here changes how the API works.

It is apart from the views because the generator takes a moment to load, and a trip should not
have to wait for it.
"""

from drf_spectacular.extensions import OpenApiViewExtension
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)
from drf_spectacular.views import SpectacularAPIView

from ..inputs import TripQuery
from .problems import PROBLEM_JSON
from .serializers import PlaceSerializer, ProblemSerializer, TripSerializer
from .views import PlacesView, TripGeoJsonView, TripView

# The docs page fills these in, so that its Execute button works right away.
EXAMPLES = [
    OpenApiExample("A town", "Dallas, TX", parameter_only=("start", "query")),
    OpenApiExample("A ZIP code", "60601", parameter_only=("start", "query")),
    OpenApiExample("A point", "41.8781,-87.6298", parameter_only=("start", "query")),
    OpenApiExample("A town", "Houston, TX", parameter_only=("finish", "query")),
    OpenApiExample("An address", "1701 Wynkoop St, Denver", parameter_only=("finish", "query")),
]
IN_JSON = OpenApiExample(
    "New York to Los Angeles",
    {"start": "New York, NY", "finish": "Los Angeles, CA", "stop_cost": 0},
    request_only=True,
)
WHEN = {
    400: "Something in the request is wrong. `field` says what, and `suggestions` how to fix it.",
    404: "There is nothing at this address.",
    405: "This address takes other methods.",
    406: "The Accept header leaves out JSON.",
    413: "The body is over 16 KB.",
    415: "The body is not JSON.",
    422: "The request is fine, but no truck can make this trip that way.",
    429: "Too many requests. `Retry-After` says how many seconds to wait.",
    503: "The free routing or address service is not answering. Try again in a minute.",
}


def problems(*statuses: int) -> dict:
    return {
        (status, PROBLEM_JSON): OpenApiResponse(ProblemSerializer, description=WHEN[status])
        for status in statuses
    }


class Trips(OpenApiViewExtension):
    target_class = "planner.api.views.TripView"

    def view_replacement(self):
        class Documented(TripView):
            @extend_schema(
                tags=["Trips"],
                summary="Plan a trip",
                description="The cheapest fuel stops for a drive between two places in the USA, "
                "with a map of the road and what the fuel costs.",
                parameters=[TripQuery],
                responses={200: TripSerializer, **problems(400, 405, 406, 422, 429, 503)},
                examples=EXAMPLES,
            )
            def get(self, request):
                return super().get(request)

            @extend_schema(
                tags=["Trips"],
                summary="Plan a trip, asked for in JSON",
                description="The same, for callers who would rather send JSON.",
                request=TripQuery,
                responses={
                    200: TripSerializer,
                    **problems(400, 405, 406, 413, 415, 422, 429, 503),
                },
                examples=[IN_JSON],
            )
            def post(self, request):
                return super().post(request)

        return Documented


class TripsAsGeoJson(OpenApiViewExtension):
    target_class = "planner.api.views.TripGeoJsonView"

    def view_replacement(self):
        class Documented(TripGeoJsonView):
            @extend_schema(
                tags=["Trips"],
                summary="Plan a trip, as GeoJSON",
                description="The road, both ends and the stops, for any map tool.",
                parameters=[TripQuery],
                responses={
                    (200, "application/geo+json"): OpenApiTypes.OBJECT,
                    **problems(400, 405, 406, 422, 429, 503),
                },
                examples=EXAMPLES,
            )
            def get(self, request):
                return super().get(request)

        return Documented


class Places(OpenApiViewExtension):
    target_class = "planner.api.views.PlacesView"

    def view_replacement(self):
        class Documented(PlacesView):
            @extend_schema(
                tags=["Places"],
                summary="Suggest towns as you type",
                description="Towns that start with these letters, biggest first, eight at most.",
                parameters=[
                    OpenApiParameter(
                        "q",
                        str,
                        required=True,
                        description="What has been typed so far",
                        examples=[
                            OpenApiExample("dal", "dal"),
                            OpenApiExample("springfield, m", "springfield, m"),
                        ],
                    )
                ],
                responses={200: PlaceSerializer(many=True), **problems(405, 406, 429)},
            )
            def get(self, request):
                return super().get(request)

        return Documented


schema_view = SpectacularAPIView.as_view()
