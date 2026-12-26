"""Turn what a person types into a place on the map, without asking anyone if we can help it."""

import re
from dataclasses import dataclass
from difflib import get_close_matches

from . import clients
from .geometry import miles_between
from .models import Town, ZipCode
from .names import (
    STATE_CODES,
    STATES,
    address_words,
    beginning,
    is_next_door,
    nickname,
    normalise,
    split_state,
    split_zip,
    state_code,
)
from .problems import TripProblem
from .regions import in_the_lower_48

THE_COUNTRY = re.compile(r"[,\s]+(U\.?S\.?(A\.?)?|United States( of America)?)$", re.I)
COORDINATES = re.compile(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
CLEARLY_BIGGEST = 5  # "Chicago" means the one in Illinois if it is this many times bigger
SAME_PLACE = 30  # miles. Two buildings of one airport are not two answers.


@dataclass(frozen=True)
class Location:
    """Where a trip starts or finishes."""

    name: str
    lat: float
    lng: float
    matched: str  # town, zip, point or address
    notes: tuple[str, ...] = ()


def find_place(text: str) -> Location:
    """A town, a ZIP code or `lat,lng` is found right here. Anything else is an address."""
    text = THE_COUNTRY.sub("", text.strip())
    if match := COORDINATES.fullmatch(text):
        return _from_coordinates(float(match[1]), float(match[2]))
    if is_next_door(text):
        raise TripProblem(
            "outside_the_usa", f"{text} is not in the USA. Pick a start and finish that are."
        )

    rest, zip_code = split_zip(text)
    city, state = split_state(rest)
    if zip_code and not re.search(r"[\d,]", city):  # with a street in front it is an address
        found = ZipCode.objects.filter(code=zip_code).first()
        if found and state in (None, found.state):
            return _on_our_list(found, "zip")
        if not city:
            raise TripProblem(
                "place_not_found",
                f"There is no ZIP code {zip_code}. Check it, or type a town and state.",
            )
    if town := _town(city, state):
        return _on_our_list(town, "town")
    return _address(text)


def suggest(text: str, limit: int = 8) -> list[Town]:
    """Towns that start with what has been typed so far, biggest first."""
    if known := nickname(text):
        return list(Town.objects.filter(key=normalise(known[0]), state=known[1]))
    city, state = split_state(text)
    if state:
        return _starting_with(city, [state])[:limit]
    if towns := _starting_with(text)[:limit]:
        return towns
    # 'dallas, t' and 'dallas te' have the first letters of a state at the end.
    city, _, begun = text.replace(",", " ").rpartition(" ")
    names = [*STATES, *STATE_CODES]
    states = {state_code(name) for name in names if name.startswith(begun.upper())}
    return _starting_with(city, states)[:limit]


def _starting_with(typed: str, states=STATES) -> list[Town]:
    key = beginning(typed)
    if not key:
        return []
    towns = Town.objects.filter(key__gte=key, key__lt=key + "~", state__in=states)
    return list(towns.order_by("-population", "key", "state")[:20])


def _town(city: str, state: str | None) -> Town | None:
    if (known := nickname(city)) and state in (None, known[1]):
        city, state = known
    key = normalise(city)
    towns = list(Town.objects.filter(key=key).order_by("-population"))
    if state:
        if found := next((town for town in towns if town.state == state), None):
            return found
        names = dict(Town.objects.filter(state=state).values_list("key", "name"))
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
    if code := state_code(city):
        raise TripProblem("ambiguous_place", f"{STATES[code]} is a state. Add a town.")
    if len(towns) < 2:
        return towns[0] if towns else None
    raise TripProblem(
        "ambiguous_place",
        f"There are {len(towns)} towns called {city}. Add the state.",
        suggestions=[town.name for town in towns[:5]],
    )


def _address(text: str) -> Location:
    """The lookup always comes up with something, so every word that was typed has to be in it."""
    hits = clients.find_address(text)
    typed = address_words(text)
    matches = [hit for hit in hits if typed <= address_words(hit.known)]
    if not matches:
        raise TripProblem(
            "place_not_found",
            f"“{text}” was not found in the USA. Try a town and state, a ZIP code, or coordinates "
            "like 32.78, -96.8.",
            suggestions=list(dict.fromkeys(hit.name for hit in hits))[:3],
        )
    best = matches[0]
    if any(miles_between((hit.lat, hit.lng), (best.lat, best.lng)) > SAME_PLACE for hit in matches):
        raise TripProblem(
            "ambiguous_place",
            f"There is more than one “{text}”. Add the town and state.",
            suggestions=list(dict.fromkeys(hit.name for hit in matches)),
        )
    _check_it_is_inside(best.name, best.lat, best.lng)
    return Location(
        best.name, best.lat, best.lng, "address", (f"“{text}” was read as {best.name}.",)
    )


def _on_our_list(place: Town | ZipCode, matched: str) -> Location:
    if place.state in ("AK", "HI"):
        raise _outside(place.name)
    return Location(place.name, place.lat, place.lng, matched)


def _from_coordinates(lat: float, lng: float) -> Location:
    name = f"{lat:g}, {lng:g}"
    if not in_the_lower_48(lat, lng) and in_the_lower_48(lng, lat):
        raise TripProblem(
            "outside_the_usa",
            f"{name} has the longitude first. Write the latitude first.",
            suggestions=[f"{lng:g}, {lat:g}"],
        )
    _check_it_is_inside(name, lat, lng)
    town = nearest_town(lat, lng)
    return Location(f"{name} (near {town})" if town else name, lat, lng, "point")


def _check_it_is_inside(name: str, lat: float, lng: float) -> None:
    if not in_the_lower_48(lat, lng):
        raise _outside(name)


def _outside(name: str) -> TripProblem:
    return TripProblem(
        "outside_the_usa",
        f"{name} is outside the lower 48 states. Pick a start and finish inside them.",
    )


def nearest_town(lat: float, lng: float, state: str | None = None) -> Town | None:
    """The closest town within about 40 miles, in this state if there is one."""
    around = Town.objects.filter(
        lat__range=(lat - 0.6, lat + 0.6), lng__range=(lng - 0.7, lng + 0.7)
    )
    in_state = [town for town in around if town.state == state]
    return min(
        in_state or around,
        key=lambda town: miles_between((lat, lng), (town.lat, town.lng)),
        default=None,
    )
