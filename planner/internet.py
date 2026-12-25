"""The only code that talks to other people's servers. All of them are free and need no key."""

import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
from itertools import pairwise
from time import perf_counter
from urllib.parse import urlsplit

import numpy as np
import urllib3
from django.conf import settings
from django.core.cache import cache

from .geometry import Road, decode, miles_between
from .problems import TripProblem

METRES_PER_MILE = 1609.344
LOWER_48 = "-125,24,-66,50"  # west, south, east, north
VALHALLA_REACH = 750  # miles in a straight line. It turns down roads over 1,500 km.
TOLERANCE = 0.02  # miles. Dropping points may move the road by this much, about 30 metres.

log = logging.getLogger(__name__)
# Connections stay open between requests, which saves setting up TLS every time.
http = urllib3.PoolManager(
    headers={"User-Agent": settings.USER_AGENT, "Accept-Encoding": "gzip"},
    timeout=urllib3.Timeout(connect=3, read=settings.HTTP_TIMEOUT),
    retries=False,
)

_calls: ContextVar[list[tuple[str, int]] | None] = ContextVar("calls", default=None)


@contextmanager
def counting_calls():
    """Collects (server, milliseconds) for every request that really goes out."""
    calls: list[tuple[str, int]] = []
    token = _calls.set(calls)
    try:
        yield calls
    finally:
        _calls.reset(token)


def _get(url: str, **params):
    """The JSON at this address, or None if the server didn't give a proper answer."""
    began = perf_counter()
    try:
        response = http.request("GET", url, fields=params)
        # OSRM says "no route" with a 400, which is an answer. Anything above that is not.
        if response.status <= 400:
            return response.json()
        log.warning("%s answered %s", url, response.status)
    except (urllib3.exceptions.HTTPError, ValueError) as error:
        log.warning("%s failed: %s", url, error)
    finally:
        if (calls := _calls.get()) is not None:
            calls.append((urlsplit(url).netloc, round((perf_counter() - began) * 1000)))
    return None


def fetch_road(*stops: tuple[float, float]) -> Road:
    """The driving route through these (lat, lng) stops, in one call.

    OSRM is asked first. If it doesn't answer, the example trips still have a stored road. For
    the others Valhalla is asked, which runs somewhere else but only takes trips up to 930 miles.
    """
    key = road_key(stops)
    if road := cache.get(key):
        return road
    road = _from_osrm(stops) or _stored(key) or _from_valhalla(stops)
    if road is None:
        raise TripProblem(
            "routing_unavailable",
            "The free routing service did not answer. Try again in a minute.",
            503,
        )
    if road.stored:
        cache.set(key, road, timeout=60)  # then ask for a new one again
    else:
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
        road = Road.from_points(decode(found["line"]), found["miles"])
        return replace(road, stored=examples["day"])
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
            return _road(decode(line), metres / METRES_PER_MILE)
        case {"code": "NoRoute" | "NoSegment"}:
            raise TripProblem("no_road", "There is no road between these two places.", 422)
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
    match _get(settings.VALHALLA_URL, json=json.dumps(question)):
        case {"trip": {"legs": legs, "summary": {"length": miles}}}:
            return _road(np.concatenate([decode(leg["shape"], 6) for leg in legs]), miles)
    return None


def _road(points, miles) -> Road:
    if miles < 1:
        raise TripProblem("too_short", "Start and finish are less than a mile apart.")
    return Road.from_points(points, miles).simplified(TOLERANCE)


def find_address(text: str) -> tuple[str, float, float] | None:
    """(name, lat, lng) of a street address or a landmark in the USA."""
    key = "address:" + sha256(" ".join(text.lower().split()).encode()).hexdigest()
    if (found := cache.get(key)) is None:
        found = _from_photon(text)
        if found is None:
            found = _from_nominatim(text)
        if found is None:
            raise TripProblem(
                "address_lookup_unavailable",
                "The free address lookup did not answer. A town and state, a ZIP code or lat,lng "
                "works without it.",
                503,
            )
        cache.set(key, found)
    return found or None


def _from_photon(text) -> tuple | None:
    """An empty tuple means it answered, and there is no such place."""
    match _get(settings.PHOTON_URL, q=text, limit=5, lang="en", bbox=LOWER_48):
        case {"features": features}:
            for feature in features:
                place, (lng, lat) = feature["properties"], feature["geometry"]["coordinates"]
                if place.get("countrycode") == "US":
                    street = [place.get("housenumber"), place.get("street")]
                    parts = [
                        place.get("name"),
                        " ".join(part for part in street if part),
                        place.get("city") or place.get("county"),
                        place.get("state"),
                    ]
                    name = ", ".join(dict.fromkeys(part for part in parts if part))
                    return name, lat, lng
            return ()
    return None


def _from_nominatim(text) -> tuple | None:
    match _get(settings.NOMINATIM_URL, q=text, countrycodes="us", format="jsonv2", limit=1):
        case [{"display_name": name, "lat": lat, "lon": lng}]:
            return name.removesuffix(", United States"), float(lat), float(lng)
        case []:
            return ()
    return None
