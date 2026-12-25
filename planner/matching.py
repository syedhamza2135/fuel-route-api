"""Find the truck stops along a route, and the mile each one sits at."""

from collections import defaultdict, namedtuple
from functools import lru_cache
from statistics import mean

import numpy as np

from .geo import closest
from .models import FuelStation
from .places import nearest_towns

Stop = namedtuple("Stop", "station mile miles_off_route listed", defaults=(True,))
UNLISTED_EVERY = 25  # miles


@lru_cache(maxsize=1)
def all_stations():
    """Every station, read from the database once and then kept in memory."""
    stations = list(FuelStation.objects.all())
    return stations, np.array([(s.lat, s.lng) for s in stations]).reshape(-1, 2)


def stations_near(markers, max_miles):
    """Stations within max_miles of the route, in the order the truck passes them.

    markers has one point per mile (see geo.mile_markers), so the row number of the
    closest marker is also the mile where the truck passes the station.
    """
    stations, points = all_stations()

    # Drop stations outside the box around the route first. It is cheap and usually
    # removes most of them. One degree is over 45 miles anywhere in the lower 48 states.
    margin = max_miles / 45
    low, high = markers.min(axis=0) - margin, markers.max(axis=0) + margin
    inside = np.flatnonzero(((points >= low) & (points <= high)).all(axis=1))
    if len(inside) == 0:
        return []

    mile, off_route = closest(points[inside], markers)
    near = np.flatnonzero(off_route <= max_miles)
    near = near[np.argsort(mile[near], kind="stable")]
    return [Stop(stations[inside[i]], int(mile[i]), float(off_route[i])) for i in near]


def unlisted_stops(markers):
    """Stand-ins for the truck stops the price list doesn't have, one every 25 miles.

    Each is "any truck stop near <town>" at the average listed price in that state.
    """
    prices = defaultdict(list)
    for station in all_stations()[0]:
        prices[station.state].append(station.price)

    miles = np.arange(0, len(markers), UNLISTED_EVERY)
    towns, _ = nearest_towns(markers[miles])
    stops = []
    for mile, town in zip(miles, towns, strict=True):
        city, state = town.name.rsplit(", ", 1)
        if state in prices:  # Alaska and Hawaii are not in the list at all
            station = FuelStation(
                name=f"Any truck stop near {town.name}",
                city=city,
                state=state,
                price=round(mean(prices[state]), 3),
                lat=round(markers[mile][0], 5),
                lng=round(markers[mile][1], 5),
            )
            stops.append(Stop(station, int(mile), 0.0, listed=False))
    return stops
