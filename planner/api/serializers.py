"""What goes in and out of the API. The docs page is built from this file."""

from django.conf import settings
from rest_framework import serializers

from ..models import Station

TANK_GALLONS = settings.TANK_MILES / settings.MILES_PER_GALLON
PLACE_HELP = "A town (`Dallas, TX`), a ZIP code, a street address, or `lat,lng`."


class TripQuery(serializers.Serializer):
    start = serializers.CharField(max_length=200, help_text=PLACE_HELP)
    finish = serializers.CharField(max_length=200, help_text=PLACE_HELP)
    start_gallons = serializers.FloatField(
        min_value=3,
        max_value=TANK_GALLONS,
        default=settings.START_GALLONS,
        help_text="Fuel in the tank at the start. It holds 50 gallons, and half is the default.",
    )
    finish_gallons = serializers.FloatField(
        min_value=3,
        max_value=TANK_GALLONS,
        required=False,
        help_text="Fuel to have left at the finish. The same as at the start unless you say so, "
        "which makes the trip pay for exactly the fuel it burns.",
    )
    stop_cost = serializers.FloatField(
        min_value=0,
        max_value=1000,
        default=settings.STOP_COST,
        help_text="Dollars an extra stop has to save to be worth making. Use 0 for the very "
        "cheapest plan, however many stops it takes.",
    )
    max_stops = serializers.IntegerField(
        min_value=0, max_value=50, required=False, help_text="No more fuel stops than this."
    )


class Rounded(serializers.FloatField):
    def __init__(self, digits: int, **kwargs):
        self.digits = digits
        super().__init__(**kwargs)

    def to_representation(self, value):
        return round(float(value), self.digits)


class SpotSerializer(serializers.Serializer):
    name = serializers.CharField()
    lat = Rounded(5)
    lng = Rounded(5)


class StopSerializer(serializers.Serializer):
    number = serializers.IntegerField()
    mile = Rounded(1, source="pump.mile", help_text="Miles from the start")
    name = serializers.CharField(source="pump.station.name")
    address = serializers.CharField(source="pump.station.address")
    city = serializers.CharField(source="pump.station.city")
    state = serializers.CharField(source="pump.station.state")
    lat = Rounded(5, source="pump.station.lat")
    lng = Rounded(5, source="pump.station.lng")
    price = Rounded(3, source="pump.price", help_text="Dollars per gallon")
    gallons = Rounded(2)
    cost = Rounded(2, help_text="Dollars")
    why = serializers.CharField(help_text="Why here, and why this much")
    tank_before = Rounded(1, help_text="Gallons left when it pulls off the road")
    tank_after = Rounded(1, help_text="Gallons when it is back on the road")
    miles_off_route = Rounded(2, source="pump.detour")
    listed = serializers.BooleanField(
        source="pump.listed", help_text="False for an estimated stop where the price list has none"
    )
    located = serializers.ChoiceField(
        source="pump.station.located",
        choices=Station.Located.choices,
        help_text="How its position is known",
    )


class OptionSerializer(serializers.Serializer):
    stops = serializers.IntegerField()
    total_fuel_cost = Rounded(2, source="cost")


class MapSerializer(serializers.Serializer):
    page = serializers.URLField(help_text="The trip on an interactive map")
    image = serializers.URLField(help_text="The same map as a picture (SVG)")


class RouteSerializer(serializers.Serializer):
    polyline = serializers.CharField(help_text="Google's encoded polyline format, 5 decimals")


class CallSerializer(serializers.Serializer):
    server = serializers.CharField()
    ms = serializers.IntegerField()


class TimingSerializer(serializers.Serializer):
    total_ms = serializers.IntegerField()
    outside_calls = CallSerializer(many=True, help_text="Every request to someone else's server")


class AssumptionsSerializer(serializers.Serializer):
    range_miles = serializers.IntegerField()
    miles_per_gallon = serializers.IntegerField()
    start_gallons = serializers.FloatField()
    finish_gallons = serializers.FloatField()
    reserve_miles = serializers.IntegerField(help_text="Never pulls off with less than this left")
    stop_cost = serializers.FloatField()


class TripSerializer(serializers.Serializer):
    start = SpotSerializer()
    finish = SpotSerializer()
    distance_miles = Rounded(1)
    total_fuel_cost = Rounded(2, help_text="Dollars")
    total_gallons = Rounded(2)
    average_price_paid = Rounded(3, allow_null=True)
    average_price_on_route = Rounded(3, allow_null=True, help_text="Of every listed station")
    saved = Rounded(2, allow_null=True, help_text="Against paying the average price on the route")
    stops = StopSerializer(many=True)
    options = OptionSerializer(
        many=True, help_text="The least it can cost for each number of stops worth making"
    )
    notes = serializers.ListField(child=serializers.CharField())
    assumptions = AssumptionsSerializer()
    timing = TimingSerializer()
    map = MapSerializer()
    route = RouteSerializer()
    credits = serializers.CharField()


class PlaceSerializer(serializers.Serializer):
    name = serializers.CharField()
    lat = Rounded(5)
    lng = Rounded(5)


class EntrySerializer(serializers.Serializer):
    when = serializers.CharField()
    status = serializers.CharField()
    what = serializers.CharField()
    here = serializers.CharField(help_text="Where it shows up in this project")


class DriverSerializer(serializers.Serializer):
    name = serializers.CharField()
    home = serializers.CharField()
    carrier = serializers.CharField()
    looking_for = serializers.CharField()
    links = serializers.DictField(child=serializers.URLField())
    log = EntrySerializer(many=True)


class ProblemSerializer(serializers.Serializer):
    """RFC 9457 problem details."""

    title = serializers.CharField()
    status = serializers.IntegerField()
    code = serializers.CharField(help_text="A fixed word to check for in code")
    detail = serializers.CharField(help_text="What went wrong and what to do about it")
    field = serializers.CharField(required=False)
    suggestions = serializers.ListField(child=serializers.CharField(), required=False)
