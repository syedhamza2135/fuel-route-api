"""What comes out of the API. Each field reads straight from the trip."""

from urllib.parse import urlencode

from django.conf import settings
from django.urls import reverse
from rest_framework import serializers

from ..geometry import encode
from ..models import Station
from ..trip import Trip

POLYLINE_TOLERANCE = 0.05  # miles. A quarter of the size, and no difference on a map.
CREDITS = (
    "Routes by OSRM or Valhalla from OpenStreetMap data, © OpenStreetMap contributors (ODbL), "
    "https://www.openstreetmap.org/copyright"
)


class Rounded(serializers.FloatField):
    def __init__(self, digits: int, **kwargs):
        self.digits = digits
        super().__init__(**kwargs)

    def to_representation(self, value):
        return round(float(value), self.digits)


class LocationSerializer(serializers.Serializer):
    name = serializers.CharField()
    lat = Rounded(5)
    lng = Rounded(5)
    matched = serializers.ChoiceField(
        choices=["town", "zip", "point", "address"], help_text="How the text was read"
    )


class BackupSerializer(serializers.Serializer):
    """Where to go if this station is closed, and what it would do to the total.

    If `name` and the rest are null there is no new stop. The other stops sell more instead.
    """

    mile = Rounded(1, source="pump.mile", allow_null=True, default=None)
    name = serializers.CharField(source="pump.station.name", allow_null=True, default=None)
    city = serializers.CharField(source="pump.station.city", allow_null=True, default=None)
    state = serializers.CharField(source="pump.station.state", allow_null=True, default=None)
    price = Rounded(3, source="pump.price", allow_null=True, default=None)
    costs_more = Rounded(2, help_text="Dollars, for the whole trip")


class StopSerializer(serializers.Serializer):
    number = serializers.IntegerField()
    mile = Rounded(1, source="pump.mile", help_text="Miles from the start")
    name = serializers.CharField(source="pump.station.name")
    street = serializers.CharField(source="pump.station.street", help_text="Empty if not known")
    address = serializers.CharField(
        source="pump.station.address", help_text="As the price list has it"
    )
    city = serializers.CharField(source="pump.station.city")
    state = serializers.CharField(source="pump.station.state")
    lat = Rounded(5, source="pump.station.lat")
    lng = Rounded(5, source="pump.station.lng")
    located = serializers.ChoiceField(
        source="pump.station.located",
        choices=Station.Located.choices,
        help_text="How its position is known",
    )
    miles_off_route = Rounded(2, source="pump.detour")
    estimated = serializers.SerializerMethodField(
        help_text="True where the price list has no stations. The stop is made up, and its price "
        "is the average in its state."
    )
    price = Rounded(3, source="pump.price", help_text="Dollars per gallon")
    gallons = Rounded(2)
    cost = Rounded(2, help_text="Dollars. Gallons times price.")
    tank_before = Rounded(1, help_text="Gallons left when it pulls off the road")
    tank_after = Rounded(1, help_text="Gallons when it is back on the road")
    why = serializers.CharField(help_text="Why here, and why this much")
    backup = BackupSerializer(
        allow_null=True,
        help_text="The next best plan without this station. Null if none has this few stops.",
    )

    def get_estimated(self, stop) -> bool:
        return not stop.pump.listed


class OptionSerializer(serializers.Serializer):
    stops = serializers.IntegerField()
    total_fuel_cost = Rounded(2, source="cost")
    chosen = serializers.BooleanField(help_text="The one in this answer")
    recommended = serializers.BooleanField(help_text="The one you get if you don't ask for stops")


class IgnoringPricesSerializer(serializers.Serializer):
    """The same trip by a driver who never looks at the price, and fills up as late as it goes."""

    stops = serializers.IntegerField()
    total_fuel_cost = Rounded(2, source="cost")


class AssumptionsSerializer(serializers.Serializer):
    range_miles = serializers.IntegerField(default=settings.TANK_MILES)
    miles_per_gallon = serializers.IntegerField(default=settings.MILES_PER_GALLON)
    tank_gallons = serializers.IntegerField(
        default=settings.TANK_MILES // settings.MILES_PER_GALLON
    )
    start_gallons = serializers.FloatField(source="request.start_gallons")
    finish_gallons = Rounded(2, source="fuel.arrives_with", help_text="What it arrives with")
    reserve_miles = serializers.FloatField(source="request.reserve_miles")
    stop_cost = serializers.FloatField(source="request.stop_cost")
    max_miles_off_route = serializers.FloatField(default=settings.MAX_DETOUR_MILES)


class CallSerializer(serializers.Serializer):
    server = serializers.CharField()
    ms = serializers.IntegerField()


class TimingSerializer(serializers.Serializer):
    total_ms = serializers.IntegerField(source="took_ms")
    outside_calls = serializers.SerializerMethodField(
        help_text="Every request this answer made to somebody else's server"
    )

    def get_outside_calls(self, trip: Trip) -> list[dict[str, str | int]]:
        return [{"server": server, "ms": ms} for server, ms in trip.calls]


class MapSerializer(serializers.Serializer):
    page = serializers.SerializerMethodField(help_text="The trip on an interactive map")
    image = serializers.SerializerMethodField(help_text="The map as a picture (SVG)")
    geojson = serializers.SerializerMethodField(help_text="The road and the stops, for any map")

    def get_page(self, trip: Trip) -> str:
        return self._url("trip-page", trip)

    def get_image(self, trip: Trip) -> str:
        return self._url("trip-image", trip)

    def get_geojson(self, trip: Trip) -> str:
        return self._url("trip-geojson", trip)

    def _url(self, view: str, trip: Trip) -> str:
        path = f"{reverse(view)}?{urlencode(trip.request.as_query())}"
        return self.context["request"].build_absolute_uri(path)


class RouteSerializer(serializers.Serializer):
    provider = serializers.CharField(source="source", help_text="Who found the road")
    polyline = serializers.SerializerMethodField(
        help_text="Google's encoded polyline format, 5 decimals"
    )

    def get_polyline(self, road) -> str:
        return encode(road.simplified(POLYLINE_TOLERANCE).points)


class TripSerializer(serializers.Serializer):
    start = LocationSerializer()
    finish = LocationSerializer()
    distance_miles = Rounded(1, source="road.length")
    total_fuel_cost = Rounded(2, source="fuel.cost", help_text="Dollars, for all the stops")
    total_gallons = Rounded(2, source="fuel.gallons")
    average_price_paid = Rounded(3, source="fuel.price_paid", allow_null=True)
    average_price_on_route = Rounded(
        3, source="fuel.usual_price", allow_null=True, help_text="Of every listed station"
    )
    estimated_cost = Rounded(
        2, source="fuel.estimated_cost", help_text="The part of the total from estimated stops"
    )
    saved = Rounded(
        2, source="fuel.saved", allow_null=True, help_text="Dollars, against `ignoring_prices`"
    )
    ignoring_prices = IgnoringPricesSerializer(source="fuel.careless", allow_null=True)
    stops = StopSerializer(many=True, source="fuel.stops")
    options = OptionSerializer(
        many=True,
        source="fuel.options",
        help_text="The least it can cost for each number of stops worth making",
    )
    notes = serializers.ListField(
        child=serializers.CharField(), help_text="What a driver should know about this plan"
    )
    map = MapSerializer(source="*")
    assumptions = AssumptionsSerializer(source="*")
    timing = TimingSerializer(source="*")
    route = RouteSerializer(source="road")
    credits = serializers.CharField(default=CREDITS)


class PlaceSerializer(serializers.Serializer):
    name = serializers.CharField()
    lat = Rounded(5)
    lng = Rounded(5)


class ProblemSerializer(serializers.Serializer):
    """Problem details, RFC 9457."""

    title = serializers.CharField()
    status = serializers.IntegerField()
    code = serializers.CharField(help_text="A fixed word to check for in code")
    detail = serializers.CharField(help_text="What went wrong and what to do about it")
    field = serializers.CharField(required=False, help_text="The setting to change")
    suggestions = serializers.ListField(
        child=serializers.CharField(), required=False, help_text="What to try for that field"
    )
    invalid_fields = serializers.DictField(
        child=serializers.CharField(),
        required=False,
        help_text="What is wrong with each field, if it is about more than one",
    )
