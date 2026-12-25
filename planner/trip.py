"""Plan one trip. This is the whole flow in one place: places, road, stations, stops."""

from dataclasses import dataclass, fields
from functools import cached_property
from time import perf_counter

from django.conf import settings

from . import internet
from .geometry import Road
from .optimizer import Plan, Truck, cheapest_plans
from .places import Spot, find_place
from .problems import TripProblem
from .reasons import notes, why_here, why_this_much
from .regions import in_the_lower_48, states_along
from .routing import find_road
from .stations import Pump, name_stand_in, pumps_along, stand_ins

UNLISTED_PENALTY = 10_000  # dollars, so that a stop without a listed price is the last resort


@dataclass(frozen=True)
class Ask:
    """What the caller wants planned."""

    start: str
    finish: str
    start_gallons: float = settings.START_GALLONS
    finish_gallons: float | None = None  # None means the same as at the start
    stop_cost: float = settings.STOP_COST
    max_stops: int | None = None

    @property
    def left_at_finish(self) -> float:
        return self.start_gallons if self.finish_gallons is None else self.finish_gallons

    def as_query(self) -> dict:
        """Only what differs from the defaults, so that links stay short."""
        return {
            field.name: value
            for field in fields(self)
            if (value := getattr(self, field.name)) != field.default
        }


@dataclass(frozen=True)
class Stop:
    number: int
    pump: Pump
    gallons: float
    cost: float
    tank_before: float  # gallons, when it pulls off the road
    tank_after: float  # gallons, when it is back on the road
    why: str
    choices: list[Pump]  # every listed station it could have picked instead
    reach: float  # the mile it could have got to without stopping here


@dataclass(frozen=True)
class Trip:
    ask: Ask
    start: Spot
    finish: Spot
    road: Road
    pumps: list[Pump]  # every listed station near the road
    stops: list[Stop]
    options: list[Plan]  # the cheapest plan for each number of stops
    notes: list[str]
    calls: list[tuple[str, int]]  # (server, milliseconds) for each outside request
    took_ms: int

    @cached_property
    def states(self):
        return states_along(self.road)

    @property
    def cost(self) -> float:
        return round(sum(stop.cost for stop in self.stops), 2)

    @property
    def gallons(self) -> float:
        return sum(stop.gallons for stop in self.stops)

    @property
    def price_paid(self) -> float | None:
        return self.cost / self.gallons if self.gallons else None

    @property
    def usual_price(self) -> float | None:
        """The average listed price along the way, which is what a driver who doesn't look pays."""
        return sum(p.price for p in self.pumps) / len(self.pumps) if self.pumps else None

    @property
    def saved(self) -> float | None:
        """Against buying the same fuel at the usual price."""
        if self.usual_price is None:
            return None
        return round(self.gallons * self.usual_price - self.cost, 2)


def plan_trip(ask: Ask) -> Trip:
    began = perf_counter()
    with internet.counting_calls() as calls:
        start, finish = _find("start", ask.start), _find("finish", ask.finish)
        road, extra_miles = find_road(start, finish)

    truck = Truck(
        tank=settings.TANK_MILES,
        reserve=settings.RESERVE_MILES,
        at_start=ask.start_gallons * settings.MILES_PER_GALLON,
        at_finish=ask.left_at_finish * settings.MILES_PER_GALLON,
    )

    listed = pumps_along(road)
    pumps, options = _options(road, listed, truck)
    allowed = [plan for plan in options if ask.max_stops is None or plan.stops <= ask.max_stops]
    if not allowed:
        raise TripProblem(
            "too_few_stops", f"This trip takes at least {options[0].stops} fuel stops.", 422
        )
    plan = min(allowed, key=lambda plan: plan.cost + ask.stop_cost * plan.stops)
    stops = _stops(plan, pumps, truck)

    return Trip(
        ask=ask,
        start=start,
        finish=finish,
        road=road,
        pumps=listed,
        stops=stops,
        options=options,
        notes=notes(stops, extra_miles, road.stored),
        calls=calls,
        took_ms=round((perf_counter() - began) * 1000),
    )


def _find(field: str, text: str) -> Spot:
    try:
        spot = find_place(text)
        if not in_the_lower_48(spot.lat, spot.lng):
            raise TripProblem(
                "outside_the_usa",
                f"{spot.name} is outside the lower 48 states, which is all the price list covers.",
            )
    except TripProblem as problem:
        problem.extra["field"] = field
        raise
    return spot


def _options(road: Road, pumps: list[Pump], truck: Truck) -> tuple[list[Pump], list[Plan]]:
    """The plans worth choosing from, and the stations they refer to."""
    if plans := _solve(road, pumps, truck):
        return pumps, _at_the_pumps(plans, pumps)

    # The price list has a gap that one tank can't cross.
    pumps = sorted(pumps + stand_ins(road, pumps), key=lambda pump: pump.mile)
    plans = _solve(road, pumps, truck)
    if not plans:
        raise TripProblem(
            "not_enough_fuel", "The truck can't make this trip with that much fuel.", 422
        )
    unlisted = [sum(not pumps[i].listed for i, _ in plan.buys) for plan in plans]
    fewest = [plan for plan, count in zip(plans, unlisted, strict=True) if count == min(unlisted)]
    return pumps, _at_the_pumps(fewest, pumps)


def _solve(road: Road, pumps: list[Pump], truck: Truck) -> list[Plan]:
    return cheapest_plans(
        miles=[pump.mile for pump in pumps],
        per_mile=[pump.price / settings.MILES_PER_GALLON for pump in pumps],
        detour=[pump.detour for pump in pumps],
        trip=road.length,
        truck=truck,
        fee=[0 if pump.listed else UNLISTED_PENALTY for pump in pumps],
    )


def _at_the_pumps(plans: list[Plan], pumps: list[Pump]) -> list[Plan]:
    """The same plans at what the driver really pays, which is whole cents at every stop."""
    paid: list[Plan] = []
    for plan in plans:
        cost = round(sum(_bill(pumps[i], bought)[1] for i, bought in plan.buys), 2)
        if not paid or cost < paid[-1].cost:
            paid.append(Plan(cost, plan.buys))
    return paid


def _bill(pump: Pump, bought: float) -> tuple[float, float]:
    """Gallons and dollars. The fuel for driving to the pump and back is bought there too."""
    gallons = (bought + 2 * pump.detour) / settings.MILES_PER_GALLON
    return gallons, round(gallons * pump.price, 2)


def _stops(plan: Plan, pumps: list[Pump], truck: Truck) -> list[Stop]:
    """The plan in gallons and dollars, with the reason for every stop."""
    mpg = settings.MILES_PER_GALLON
    stops = []
    fuel, here = truck.at_start, 0.0
    for number, (index, bought) in enumerate(plan.buys, start=1):
        pump = pumps[index]
        if not pump.listed:
            name_stand_in(pump)
        reach = here + fuel - truck.reserve  # how far it could have gone since the last stop
        choices = [p for p in pumps if p.listed and here < p.mile <= reach + 1e-6]
        fuel -= pump.mile - here
        here = pump.mile
        gallons, cost = _bill(pump, bought)
        after = pumps[plan.buys[number][0]] if number < plan.stops else None
        fills_to = here + fuel + bought - truck.reserve
        stops.append(
            Stop(
                number=number,
                pump=pump,
                gallons=gallons,
                cost=cost,
                tank_before=fuel / mpg,
                tank_after=(fuel + bought) / mpg,
                why=f"{why_here(pump, choices)} {why_this_much(pump, after, fills_to, truck)}",
                choices=choices,
                reach=reach,
            )
        )
        fuel += bought
    return stops
