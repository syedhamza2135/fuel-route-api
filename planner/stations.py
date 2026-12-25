"""The truck stops along a road, and what to do where the price list has none."""

from dataclasses import dataclass
from functools import cache

import numpy as np
from django.conf import settings
from django.db.models import Avg

from .geometry import Road
from .models import Station
from .places import nearest_town
from .problems import TripProblem
from .regions import region_at

STAND_IN_EVERY = 10  # miles


@dataclass(frozen=True)
class Pump:
    """A station as seen from the road."""

    mile: float
    detour: float  # miles from the road to the pump
    price: float  # dollars per gallon
    station: Station
    listed: bool = True


@cache
def _price_list():
    """Every station, with its positions and prices as arrays. Read from the database once."""
    stations = list(Station.objects.annotate(price=Avg("prices__dollars")))
    if not stations:
        raise TripProblem(  # raising also means this empty answer is not remembered
            "no_prices", "No fuel prices are loaded. Run: python manage.py load_data", 503
        )
    points = np.array([(station.lat, station.lng) for station in stations])
    prices = np.array([float(station.price) for station in stations])
    return stations, points, prices


def pumps_along(road: Road) -> list[Pump]:
    """The listed stations near this road, in the order the truck passes them."""
    stations, points, prices = _price_list()
    detour, mile = road.nearest(points, within=settings.MAX_DETOUR_MILES)
    near = np.flatnonzero(np.isfinite(detour))
    near = near[np.argsort(mile[near], kind="stable")]
    return [Pump(float(mile[i]), float(detour[i]), float(prices[i]), stations[i]) for i in near]


def stand_ins(road: Road, pumps: list[Pump]) -> list[Pump]:
    """Estimated stops for the stretches where the price list has no stations at all.

    The big one is California, where its 8 stations are all in the far south-east. There are
    real truck stops on those roads. We just don't know their prices, so each stand-in has the
    average listed price in its state.
    """
    miles = np.arange(STAND_IN_EVERY / 2, road.length, STAND_IN_EVERY)
    listed = np.array([pump.mile for pump in pumps])
    if len(listed):
        gap = np.abs(miles[:, None] - listed).min(axis=1)
        miles = miles[gap > STAND_IN_EVERY]
    spots = road.at(miles)
    average = dict(Station.objects.values_list("state").annotate(Avg("prices__dollars")))
    overall = _price_list()[2].mean()
    return [
        Pump(
            mile=float(mile),
            detour=0.0,
            price=round(float(average.get(state, overall)), 3),
            station=Station(state=state, lat=round(lat, 5), lng=round(lng, 5)),
            listed=False,
        )
        for mile, state, (lat, lng) in zip(miles, region_at(spots), spots.tolist(), strict=True)
    ]


def name_stand_in(pump: Pump) -> None:
    """Say where it is. Only done for the few that end up in a plan."""
    station = pump.station
    if town := nearest_town(station.lat, station.lng):
        station.city, station.state = town.name.rsplit(", ", 1)
    else:  # nothing for 40 miles around
        station.city = f"mile {pump.mile:.0f}"
    station.name = f"Any truck stop near {station.city}"
    station.address = "Not in the price list"
    station.located = Station.Located.TOWN
