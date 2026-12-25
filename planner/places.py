"""Turn what a person types into a place on the map, without asking anyone if we can help it."""

import re
from dataclasses import dataclass
from difflib import get_close_matches

from . import internet
from .geometry import miles_between
from .models import Place
from .names import STATE_CODES, STATES, normalise, split_state
from .problems import TripProblem

COORDINATES = re.compile(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
ZIP_CODE = re.compile(r"(?:[A-Z]{2}\s+)?(\d{5})(?:-\d{4})?", re.I)
CLEARLY_BIGGEST = 5  # "Chicago" means the one in Illinois if it is this many times bigger


@dataclass(frozen=True)
class Spot:
    name: str
    lat: float
    lng: float


def find_place(text: str) -> Spot:
    """A town, a ZIP code or `lat,lng` is found right here. Anything else is an address."""
    text = re.sub(r"[,\s]+(U\.?S\.?(A\.?)?|United States)$", "", text.strip(), flags=re.I)
    if match := COORDINATES.fullmatch(text):
        return _from_coordinates(float(match[1]), float(match[2]))
    if match := ZIP_CODE.fullmatch(text):
        if place := Place.objects.filter(key=match[1]).first():
            return _spot(place)
        raise TripProblem("place_not_found", f"There is no ZIP code {match[1]}.")

    city, state = split_state(text)
    if place := _town(city, state):
        return _spot(place)
    if found := internet.find_address(text):
        return Spot(*found)
    raise TripProblem(
        "place_not_found",
        f"“{text}” was not found in the USA. Try a town and state, a ZIP code, or lat,lng.",
    )


def suggest(text: str, limit: int = 8) -> list[Place]:
    """Towns that start with what has been typed so far, biggest first."""
    city, _, state = text.partition(",")
    key, state = normalise(city), state.strip().upper()
    if not key:
        return []
    towns = Place.objects.filter(key__gte=key, key__lt=key + "~")
    if state:
        codes = {code for name, code in STATE_CODES.items() if name.startswith(state)}
        towns = towns.filter(state__in=codes | {state})
    return list(towns.order_by("-population", "key", "state")[:limit])


def _town(city: str, state: str | None) -> Place | None:
    key = normalise(city)
    towns = list(Place.objects.filter(key=key).order_by("-population"))
    if state:
        if found := next((town for town in towns if town.state == state), None):
            return found
        names = dict(Place.objects.filter(state=state, key__gt="A").values_list("key", "name"))
        if close := get_close_matches(key, names, n=3, cutoff=0.8):
            raise TripProblem(
                "place_not_found",
                f"There is no {city} in {STATES[state]}.",
                suggestions=[names[match] for match in close],
            )
        return None

    # "Chicago" can only mean the big one. "Springfield" could be many, so ask.
    runner_up = towns[1].population if len(towns) > 1 else 0
    if towns and towns[0].population > CLEARLY_BIGGEST * max(runner_up, 10_000):
        return towns[0]
    if key in STATE_CODES:
        raise TripProblem("ambiguous_place", f"{city} is a state. Add a town.")
    if len(towns) < 2:
        return towns[0] if towns else None
    raise TripProblem(
        "ambiguous_place",
        f"There are {len(towns)} towns called {city}. Add the state.",
        suggestions=[town.name for town in towns[:5]],
    )


def _spot(place: Place) -> Spot:
    return Spot(place.name, place.lat, place.lng)


def _from_coordinates(lat: float, lng: float) -> Spot:
    town = nearest_town(lat, lng)
    return Spot(f"{lat:g}, {lng:g}" + (f" (near {town})" if town else ""), lat, lng)


def nearest_town(lat: float, lng: float) -> Place | None:
    """The closest town within about 40 miles."""
    around = Place.objects.filter(
        lat__range=(lat - 0.6, lat + 0.6), lng__range=(lng - 0.7, lng + 0.7), key__gt="A"
    )
    return min(
        around, key=lambda town: miles_between((lat, lng), (town.lat, town.lng)), default=None
    )
