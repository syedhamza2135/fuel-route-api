"""Plan one trip. This is the whole flow in one place: places, road, fuel."""

from dataclasses import asdict, dataclass, field
from functools import cached_property
from time import perf_counter
from typing import Any

from django.conf import settings

from .clients import outside_calls
from .fuel import FuelPlan, plan_fuel
from .geometry import Road
from .optimizer import Truck
from .places import Location, find_place
from .problems import TripProblem
from .regions import states_along
from .routing import find_road
from .stations import price_list


def _usual(name: str) -> Any:
    """The value in the settings, read when a request is made and not when this file is."""
    return field(default_factory=lambda: getattr(settings, name))


@dataclass(frozen=True)
class TripRequest:
    """What the caller wants planned."""

    start: str
    finish: str
    start_gallons: float = _usual("START_GALLONS")
    finish_gallons: float | None = None  # None means as much as at the start, up to half a tank
    reserve_miles: float = _usual("RESERVE_MILES")
    stop_cost: float = _usual("STOP_COST")
    stops: int | None = None  # None means the number that is worth it

    @property
    def truck(self) -> Truck:
        at_finish = self.finish_gallons
        if at_finish is None:
            at_finish = min(self.start_gallons, settings.START_GALLONS)
        return Truck(
            tank=settings.TANK_MILES,
            reserve=self.reserve_miles,
            at_start=self.start_gallons * settings.MILES_PER_GALLON,
            at_finish=at_finish * settings.MILES_PER_GALLON,
        )

    def as_query(self) -> dict:
        """Only what differs from the usual, so that links stay short."""
        usual = asdict(TripRequest(self.start, self.finish))
        return {
            name: value
            for name, value in asdict(self).items()
            if name in ("start", "finish") or value != usual[name]
        }


@dataclass(frozen=True)
class Trip:
    request: TripRequest
    start: Location
    finish: Location
    road: Road
    fuel: FuelPlan
    notes: list[str]
    calls: list[tuple[str, int]]  # (server, milliseconds) for each outside request
    took_ms: int

    @property
    def ends_as_it_began(self) -> bool:
        """With the same fuel in the tank, so that the total pays for every mile."""
        return abs(self.fuel.arrives_with - self.request.start_gallons) < 0.05

    @cached_property
    def states(self) -> list[tuple[str, float, float]]:
        return states_along(self.road)


def plan_trip(request: TripRequest) -> Trip:
    began = perf_counter()
    with outside_calls() as calls:
        start, finish = _find("start", request.start), _find("finish", request.finish)
        road, notes = find_road(start, finish)
    fuel = plan_fuel(
        road,
        price_list(),
        request.truck,
        stop_cost=request.stop_cost,
        stops=request.stops,
        settle=request.finish_gallons is None,
    )
    return Trip(
        request=request,
        start=start,
        finish=finish,
        road=road,
        fuel=fuel,
        notes=[*start.notes, *finish.notes, *notes, *fuel.notes],
        calls=calls,
        took_ms=round((perf_counter() - began) * 1000),
    )


def _find(end: str, text: str) -> Location:
    try:
        return find_place(text)
    except TripProblem as problem:
        problem.extra["field"] = end
        raise
