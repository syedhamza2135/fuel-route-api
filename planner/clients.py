"""The only code that talks to other people's servers. All of them are free and need no key.

Being free, they can be slow or down, so nothing here waits long. A server that fails is left
alone for a while, and none of them is asked more often than its owners would like.
"""

import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from itertools import pairwise
from time import monotonic, perf_counter
from urllib.parse import urlsplit

import numpy as np
import urllib3
from django.conf import settings
from django.core.cache import cache

from .geometry import Road, decode, miles_between
from .names import STATE_CODES
from .problems import TripProblem

METRES_PER_MILE = 1609.344
LOWER_48 = "-125,24,-66,50"  # west, south, east, north
VALHALLA_REACH = 750  # miles in a straight line. It turns down roads over 1,500 km.
TOLERANCE = 0.02  # miles. Dropping points may move the road by this much, about 30 metres.

CONNECT, READ = 2, 4  # seconds. A healthy answer takes well under one.
ALL_TOGETHER = 8  # seconds for every outside call that one trip makes
LEFT_ALONE = 30  # seconds after a server fails
A_MINUTE = 60  # the most requests a minute to one server, which is OSRM's limit of one a second

Point = tuple[float, float]  # (lat, lng)

log = logging.getLogger(__name__)
# Connections stay open between requests, which saves setting up TLS every time.
http = urllib3.PoolManager(
    headers={"User-Agent": settings.USER_AGENT, "Accept-Encoding": "gzip"}, retries=False
)


@dataclass
class _Calls:
    until: float
    made: list[tuple[str, int]]


_calls: ContextVar[_Calls | None] = ContextVar("calls", default=None)


@contextmanager
def outside_calls():
    """Collects (server, milliseconds) for every request, and gives all of them one deadline."""
    calls = _Calls(until=perf_counter() + ALL_TOGETHER, made=[])
    token = _calls.set(calls)
    try:
        yield calls.made
    finally:
        _calls.reset(token)


def _get(url: str, **params):
    """The JSON at this address, or None if the server didn't give a proper answer in time."""
    server = urlsplit(url).netloc
    began = perf_counter()
    calls = _calls.get() or _Calls(until=began + ALL_TOGETHER, made=[])
    left = calls.until - began
    if left < 0.1 or cache.get(f"down:{server}") or _asked_too_often(server):
        return None
    try:
        timeout = urllib3.Timeout(total=left, connect=CONNECT, read=READ)
        response = http.request("GET", url, fields=params, timeout=timeout)
        # OSRM says "no route" with a 400, which is an answer. Anything above that is not.
        if response.status <= 400:
            return response.json()
        log.warning("%s answered %s", server, response.status)
    except (urllib3.exceptions.HTTPError, ValueError) as error:
        log.warning("%s failed: %s", server, type(error).__name__)
    finally:
        calls.made.append((server, round((perf_counter() - began) * 1000)))
    cache.set(f"down:{server}", True, timeout=LEFT_ALONE)
    return None


def _asked_too_often(server: str) -> bool:
    key = f"asked:{server}:{monotonic() // 60:.0f}"
    cache.add(key, 0, timeout=120)
    return cache.incr(key) > A_MINUTE


# --- Roads ------------------------------------------------------------------------------------


def fetch_road(*stops: Point) -> Road:
    """The driving route through these stops, in one call or none.

    The example trips have their road in the repo, so the front page never waits for anyone. For
    the rest OSRM is asked. If it doesn't answer, Valhalla is, which runs somewhere else but only
    takes trips up to 930 miles.
    """
    key = road_key(stops)
    road = cache.get(key) or _stored(key) or _from_osrm(stops) or _from_valhalla(stops)
    if road is None:
        raise TripProblem(
            "routing_unavailable",
            "The free routing services are not answering. Try again in a minute.",
            503,
        )
    cache.set(key, road)
    return road


def fetch_truck_road(*stops: Point) -> Road | None:
    """The same from Valhalla alone, which plans for trucks and avoids crossing a border."""
    key = "truck-" + road_key(stops)
    road = cache.get(key) or _from_valhalla(stops)
    if road:
        cache.set(key, road)
    return road


def road_key(stops) -> str:
    return "road:" + ";".join(f"{lat:.5f},{lng:.5f}" for lat, lng in stops)


@lru_cache
def _examples() -> dict:
    return json.loads((settings.DATA_DIR / "example_roads.json").read_text())


def _stored(key: str) -> Road | None:
    """OSRM's answer from the day that scripts/store_example_roads.py was run."""
    examples = _examples()
    if found := examples["roads"].get(key):
        source = f"OSRM, saved on {examples['day']}"
        return Road.from_points(decode(found["line"]), found["miles"], source)
    return None


def _from_osrm(stops) -> Road | None:
    path = ";".join(f"{lng:.5f},{lat:.5f}" for lat, lng in stops)
    answer = _get(
        f"{settings.OSRM_URL}/{path}",
        overview="full",
        geometries="polyline",
        continue_straight="true",
    )
    match answer:
        case {"code": "Ok", "routes": [{"geometry": line, "distance": metres}, *_]}:
            return _road(decode(line), metres / METRES_PER_MILE, "OSRM")
        case {"code": "NoRoute" | "NoSegment"}:
            raise TripProblem(
                "no_road", "There is no road between these two places. Try a town nearby.", 422
            )
    return None


def _from_valhalla(stops) -> Road | None:
    if sum(miles_between(a, b) for a, b in pairwise(stops)) > VALHALLA_REACH:
        return None
    question = {
        "locations": [{"lat": lat, "lon": lng} for lat, lng in stops],
        "costing": "truck",
        "units": "miles",
        "directions_type": "none",
    }
    # Without spaces, because a space becomes a "+" in the address and Valhalla can't read that.
    match _get(settings.VALHALLA_URL, json=json.dumps(question, separators=(",", ":"))):
        case {"trip": {"legs": legs, "summary": {"length": miles}}}:
            points = np.concatenate([decode(leg["shape"], 6) for leg in legs])
            return _road(points, miles, "Valhalla")
    return None


def _road(points, miles, source) -> Road:
    if miles < 1:
        raise too_short()
    return Road.from_points(points, miles, source).simplified(TOLERANCE)


def too_short() -> TripProblem:
    return TripProblem(
        "too_short",
        "Start and finish are less than a mile apart. Pick a finish farther away.",
        422,
    )


# --- Addresses --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Hit:
    """Something that an address lookup came up with."""

    name: str
    lat: float
    lng: float
    known: str  # all that the service says about it, to hold against what was typed


def find_address(text: str) -> list[Hit]:
    """Street addresses and landmarks in the USA that look like this, the best first."""
    key = "address:" + sha256(" ".join(text.lower().split()).encode()).hexdigest()
    if (hits := cache.get(key)) is None:
        hits = _from_photon(text)
        if hits is None:
            hits = _from_nominatim(text)
        if hits is None:
            raise TripProblem(
                "address_lookup_unavailable",
                "The free address lookup is not answering. A town and state, a ZIP code or "
                "coordinates work without it.",
                503,
            )
        cache.set(key, hits)
    return hits


def _from_photon(text) -> list[Hit] | None:
    match _get(settings.PHOTON_URL, q=text, limit=5, lang="en", bbox=LOWER_48):
        case {"features": features}:
            return [
                _photon_hit(feature["properties"], *feature["geometry"]["coordinates"])
                for feature in features
                if feature["properties"].get("countrycode") == "US"
            ]
    return None


def _photon_hit(place, lng, lat) -> Hit:
    street = " ".join(filter(None, (place.get("housenumber"), place.get("street"))))
    state = place.get("state", "")
    town = place.get("city") or place.get("county")
    name = ", ".join(dict.fromkeys(filter(None, (place.get("name"), street, town, state))))
    known = [place.get(part) for part in ("district", "locality", "county", "postcode")]
    known.append(STATE_CODES.get(state.upper()))
    return Hit(name, lat, lng, " ".join(filter(None, (name, *known))))


def _from_nominatim(text) -> list[Hit] | None:
    answer = _get(settings.NOMINATIM_URL, q=text, countrycodes="us", format="jsonv2", limit=5)
    if not isinstance(answer, list):
        return None
    hits = []
    for place in answer:
        name = place["display_name"].removesuffix(", United States")
        codes = [STATE_CODES.get(part.strip().upper(), "") for part in name.split(",")]
        known = " ".join([name, *codes])
        hits.append(Hit(name, float(place["lat"]), float(place["lon"]), known))
    return hits
