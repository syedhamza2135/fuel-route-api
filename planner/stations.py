"""The truck stops along a road, and what to do where the price list has none."""

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cache, cached_property
from itertools import pairwise

import numpy as np
from django.conf import settings

from .geometry import Road
from .models import Station
from .places import nearest_town
from .problems import TripProblem
from .regions import states_along

# No pump is closer to the road than this. Many stations are placed at their highway exit, which
# is a point on the road, but the ones placed exactly are typically a quarter of a mile from it.
CLOSEST = 0.25  # miles
# Nowhere on a main road is it this far to the next truck stop. (The record is 106 miles, on I-70
# in Utah.) If the price list has none for longer, the hole is in the list.
HOLE = 120  # miles
ESTIMATE_EVERY = 10  # miles


@dataclass(frozen=True)
class Pump:
    """A station as seen from the road."""

    mile: float
    detour: float  # miles from the road to the pump
    price: float  # dollars per gallon
    station: Station
    listed: bool = True  # False for an estimated stop


class PriceList:
    """Every station, with positions and prices as arrays to hold a whole road against."""

    def __init__(self, rows: Sequence[tuple]):
        """Each row has a station's columns, in the order of the model."""
        self.rows = rows
        *_, states, lats, lngs, _, prices = zip(*rows, strict=True)
        self.states = np.array(states)
        self.points = np.column_stack((lats, lngs)).astype(float)
        self.prices = np.array(prices, dtype=float)

    def along(self, road: Road) -> list[Pump]:
        """The stations near this road, in the order the truck passes them.

        On a trip of a few miles, near is closer: nobody drives further for fuel than for the trip.
        """
        near_enough = min(settings.MAX_DETOUR_MILES, road.length / 2)
        distance, mile = road.nearest(self.points, within=near_enough)
        near = np.flatnonzero(np.isfinite(distance))
        near = near[np.argsort(mile[near], kind="stable")]
        return [
            Pump(
                mile=float(mile[i]),
                detour=max(float(distance[i]), CLOSEST),
                price=float(self.prices[i]),
                station=Station(*self.rows[i]),
            )
            for i in near
        ]

    @cached_property
    def averages(self) -> dict[str, float]:
        """The average price in each state. Every station counts once."""
        return {
            str(state): round(float(self.prices[self.states == state].mean()), 3)
            for state in np.unique(self.states)
        }


@cache
def price_list() -> PriceList:
    """Read from the database once."""
    rows = list(Station.objects.values_list())
    if not rows:  # raising also means that this empty answer is not remembered
        raise TripProblem(
            "no_prices", "No fuel prices are loaded. Run: python manage.py load_data", 503
        )
    return PriceList(rows)


def estimated_stops(road: Road, pumps: list[Pump], averages: dict[str, float]) -> list[Pump]:
    """Made-up stops for the long stretches where the price list has no stations.

    The big one is California, where its 8 stations are all in the far south-east. There are real
    truck stops on those roads. We just don't know their prices, so each of these has the average
    listed price in its state.
    """
    edges = [0.0, *(pump.mile for pump in pumps), road.length]
    holes = [(a, b) for a, b in pairwise(edges) if b - a > HOLE or not pumps]
    miles = [
        mile
        for a, b in holes
        for mile in np.arange(a + min(ESTIMATE_EVERY, b - a) / 2, b, ESTIMATE_EVERY).tolist()
    ]
    # Washington, DC has no listed station, so a stop there takes the price of the next state.
    states = [visit for visit in states_along(road) if visit[0] in averages]
    if not states:
        return []
    ends = [end for *_, end in states[:-1]]
    return [
        Pump(
            mile=mile,
            detour=CLOSEST,
            price=averages[state := states[bisect_left(ends, mile)][0]],
            station=Station(
                state=state,
                lat=round(lat, 5),
                lng=round(lng, 5),
                located=Station.Located.ESTIMATE,
            ),
            listed=False,
        )
        for mile, (lat, lng) in zip(miles, road.at(miles).tolist(), strict=True)
    ]


def named(pump: Pump) -> Pump:
    """Say where an estimated stop is. Only done for the few that end up in a plan."""
    if pump.listed:
        return pump
    here = pump.station
    town = nearest_town(here.lat, here.lng, here.state)
    city = town.name.rsplit(", ", 1)[0] if town else f"mile {pump.mile:.0f}"
    station = Station(
        name=f"Any truck stop near {city}",
        address="Not in the price list",
        city=city,
        state=here.state,
        lat=here.lat,
        lng=here.lng,
        located=here.located,
    )
    return replace(pump, station=station)
