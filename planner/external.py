"""The only code that talks to the internet. Every answer is cached.

Both functions return (answer, calls), where calls is how many requests really went out.
"""

import logging

import requests
from django.conf import settings
from django.core.cache import cache

from .errors import TripError

METRES_PER_MILE = 1609.344
log = logging.getLogger(__name__)

# One session keeps the connection open, which saves a TLS handshake on every call.
session = requests.Session()
session.headers["User-Agent"] = "fuel-route-api (coding exercise)"


def fetch_route(start, finish):
    """Driving route from OSRM's free server, in a single call."""
    points = f"{start.lng:.5f},{start.lat:.5f};{finish.lng:.5f},{finish.lat:.5f}"
    key = f"route:{points}"
    if route := cache.get(key):
        return route, 0

    urls = [f"{server}/route/v1/driving/{points}" for server in settings.OSRM_SERVERS]
    params = {"overview": "full", "geometries": "polyline"}
    data, calls = _first_answer(urls, params, "routing")
    if data.get("code") != "Ok":
        raise TripError(f"There is no driving route from {start.name} to {finish.name}.", 422)

    best = data["routes"][0]
    route = {"miles": best["distance"] / METRES_PER_MILE, "polyline": best["geometry"]}
    cache.set(key, route)
    return route, calls


def geocode(text):
    """Street addresses go to OpenStreetMap's Nominatim. Towns never get this far."""
    key = f"place:{' '.join(text.lower().split())}".replace(" ", "_")
    if (found := cache.get(key)) is not None:
        return found or None, 0

    params = {"q": text, "countrycodes": "us", "format": "jsonv2", "limit": 1}
    url = f"{settings.NOMINATIM_URL}/search"
    results, calls = _first_answer([url], params, "address lookup")
    found = ()
    if isinstance(results, list) and results:  # a query it can't read gets an error object
        top = results[0]
        found = (top["display_name"], float(top["lat"]), float(top["lon"]))
    cache.set(key, found)
    return found or None, calls


def _first_answer(urls, params, service):
    """Ask each server in turn until one answers."""
    for calls, url in enumerate(urls, start=1):
        try:
            response = session.get(url, params=params, timeout=settings.HTTP_TIMEOUT)
            # OSRM says "NoRoute" with a 400, which is an answer. Anything worse is not.
            if response.status_code <= 400:
                return response.json(), calls
            log.warning("%s server answered %s: %s", service, response.status_code, url)
        except (requests.RequestException, ValueError) as error:
            log.warning("%s server failed: %s", service, error)
    raise TripError(f"The free {service} service did not answer. Please try again.", 502)
