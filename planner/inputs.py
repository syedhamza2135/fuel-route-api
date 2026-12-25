"""What a caller can ask for. The page and the API share it, and the docs are built from it."""

from collections.abc import Mapping
from difflib import get_close_matches
from typing import cast

from django.conf import settings
from django.utils.datastructures import MultiValueDict
from rest_framework import serializers

TANK_GALLONS = settings.TANK_MILES // settings.MILES_PER_GALLON
PLACE_HELP = "A town (`Dallas, TX`), a ZIP code, a street address, or `lat,lng`."


def place(name: str) -> serializers.CharField:
    message = f"Add a {name}."
    return serializers.CharField(
        max_length=200,
        help_text=PLACE_HELP,
        error_messages={
            **dict.fromkeys(("required", "blank", "null"), message),
            "invalid": f"The {name} has to be text.",
            "max_length": f"The {name} is too long. Use a town and state, or a ZIP code.",
        },
    )


def number(name: str, low: int, high: int, *, whole=False, **options) -> serializers.Field:
    """Whatever is wrong with it, one sentence says what it should be, in the words of the form."""
    kind = "a whole number" if whole else "a number"
    message = f"{name} must be {kind} from {low:,} to {high:,}."
    wrong = ("invalid", "null", "min_value", "max_value", "max_string_length", "overflow")
    return (serializers.IntegerField if whole else serializers.FloatField)(
        min_value=low, max_value=high, error_messages=dict.fromkeys(wrong, message), **options
    )


class TripQuery(serializers.Serializer):
    """Every value has a default except the two places."""

    default_error_messages = {"invalid": "Send a JSON object with start and finish."}

    start = place("start")
    finish = place("finish")
    start_gallons = number(
        "Gallons at the start",
        3,
        TANK_GALLONS,
        default=settings.START_GALLONS,
        help_text=f"Fuel in the tank at the start. The tank holds {TANK_GALLONS} gallons.",
    )
    finish_gallons = number(
        "Gallons left at the end",
        3,
        TANK_GALLONS,
        required=False,
        help_text="Fuel to have left at the finish. Leave it out to end with what it started "
        f"with, up to {settings.START_GALLONS} gallons, so that the trip pays for the fuel it "
        "burns.",
    )
    reserve_miles = number(
        "Miles of fuel to keep in reserve",
        0,
        100,
        default=settings.RESERVE_MILES,
        help_text="Always have fuel for this many miles left when pulling off the road. Use 0 to "
        "drive the tank empty.",
    )
    stop_cost = number(
        "Dollars an extra stop has to save",
        0,
        1000,
        default=settings.STOP_COST,
        help_text="Dollars an extra stop has to save to be worth making. Use 0 for the very "
        "cheapest plan, however many stops it takes.",
    )
    stops = number(
        "Stops",
        0,
        50,
        whole=True,
        required=False,
        help_text="Ask for this many fuel stops instead of the best number.",
    )

    def to_internal_value(self, data):
        """A misspelled name would otherwise be left out without a word, and change the plan."""
        wrong = {}
        for name in data if isinstance(data, Mapping) else ():
            if name not in self.fields:
                close = get_close_matches(str(name), self.fields, n=1)
                hint = f" Did you mean {close[0]}?" if close else ""
                wrong[str(name)] = [f"There is no setting called {name}.{hint}"]
            elif isinstance(data, MultiValueDict) and len(data.getlist(name)) > 1:
                wrong[name] = [f"{name} is there more than once."]
        try:
            values = super().to_internal_value(data)
        except serializers.ValidationError as error:
            raise serializers.ValidationError(cast(dict, error.detail) | wrong) from error
        if wrong:
            raise serializers.ValidationError(wrong)
        return values

    def validate(self, values):
        reserve = values["reserve_miles"] / settings.MILES_PER_GALLON
        for name in ("start_gallons", "finish_gallons"):
            if values.get(name, reserve) < reserve:
                raise serializers.ValidationError(
                    {name: f"The reserve is {reserve:g} gallons, so this has to be at least that."}
                )
        return values
