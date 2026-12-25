"""Turn what a person types into coordinates, without calling anyone if we can help it."""

import csv
import re
from collections import namedtuple
from functools import lru_cache

import numpy as np
from django.conf import settings

from . import external
from .errors import TripError
from .geo import closest

Place = namedtuple("Place", "name lat lng population", defaults=(0,))

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip
STATE_CODES = {name.upper(): code for code, name in STATES.items()}

COORDINATES = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
SHORT_FORMS = {"ST": "SAINT", "STE": "SAINTE", "FT": "FORT", "MT": "MOUNT"}
# Coordinates farther than this from any US town are not in the USA. It is a rough check:
# Toronto is 27 miles from a town in New York, so it gets through.
FARTHEST_FROM_A_TOWN = 60
CLEARLY_BIGGEST = 5  # "Chicago" means the one in Illinois if it is this many times bigger


def normalise(city):
    """'St. Louis' and 'Saint Louis' should be the same town."""
    city = re.sub(r"[.'`]", "", city.upper())
    words = re.sub(r"[-/\s]+", " ", city).split()
    if len(words) > 1:
        words[0] = SHORT_FORMS.get(words[0], words[0])
    return " ".join(words)


@lru_cache(maxsize=1)
def us_places():
    """{(town, state): Place} for about 35,800 US towns."""
    places = {}
    with open(settings.US_PLACES_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = f"{row['city']}, {row['state']}"
            key = (normalise(row["city"]), row["state"])
            population = int(row["population"] or 0)
            places[key] = Place(name, float(row["lat"]), float(row["lng"]), population)
    return places


def find_place(text):
    """Return (Place, outside_calls). Outside calls are 0 unless the text is a street address."""
    match = COORDINATES.match(text)
    if match:
        return _from_coordinates(float(match[1]), float(match[2])), 0

    city, state = _split(text)
    if state:
        place = us_places().get((normalise(city), state))
        if place:
            return place, 0
    elif place := _town_without_state(city):
        return place, 0

    found, calls = external.geocode(text)
    if found is None:
        raise TripError(f'"{text}" was not found in the USA. Try "City, ST" or "lat,lng".')
    return Place(*found), calls


def _split(text):
    """'Dallas, TX', 'Dallas TX' and 'Dallas, Texas' all give ('Dallas', 'TX')."""
    text = re.sub(r"[,\s]+(U\.?S\.?(A\.?)?|United States)$", "", text.strip(), flags=re.I)
    head, _, tail = text.rpartition(",")
    if not head:
        head, _, tail = text.rpartition(" ")
    tail = tail.replace(".", "").strip().upper()
    code = tail if tail in STATES else STATE_CODES.get(tail)
    return (head.strip(), code) if head and code else (text, None)


def _town_without_state(city):
    """'Chicago' can only mean the big one. 'Springfield' could be many, so ask."""
    wanted = normalise(city)
    matches = [place for (name, _), place in us_places().items() if name == wanted]
    if not matches:
        return None
    matches.sort(key=lambda place: -place.population)
    biggest, *others = matches
    runner_up = others[0].population if others else 0
    if biggest.population > CLEARLY_BIGGEST * max(runner_up, 10_000):
        return biggest
    if wanted in STATE_CODES:
        raise TripError(f'"{city}" is a state. Add a town, for example "Dallas, TX".')
    if not others:
        return biggest
    examples = "; ".join(place.name for place in matches[:3])
    raise TripError(f'There is more than one "{city}". Add the state, for example: {examples}.')


def nearest_towns(points):
    """The US town closest to each (lat, lng), and how many miles away it is."""
    places = list(us_places().values())
    rows, miles = closest(points, np.array([(p.lat, p.lng) for p in places]))
    return [places[row] for row in rows], miles


def _from_coordinates(lat, lng):
    towns, miles = nearest_towns(np.array([[lat, lng]]))
    if miles[0] > FARTHEST_FROM_A_TOWN:
        raise TripError(f"{lat}, {lng} is not in the USA.")
    return Place(f"{lat}, {lng} (near {towns[0].name})", lat, lng)
