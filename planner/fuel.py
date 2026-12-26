"""From a road and a price list to fuel stops, in gallons and dollars. No internet, no clock."""

from dataclasses import dataclass, replace
from math import ceil, floor
from statistics import mean

from django.conf import settings
from django.contrib.humanize.templatetags.humanize import apnumber

from .geometry import Road
from .optimizer import Plan, Solver, Truck
from .problems import TripProblem
from .reasons import gallons, order, why_here
from .stations import PriceList, Pump, estimated_stops, named

AVOID = 10_000  # dollars, so that a stop without a listed price is the last resort


@dataclass(frozen=True)
class Backup:
    """The next best plan: the cheapest one that leaves a station out and has no more stops."""

    pump: Pump | None  # where it goes instead, or None if the other stops can make up for it
    costs_more: float  # dollars, for the whole trip


@dataclass(frozen=True)
class Stop:
    number: int
    pump: Pump
    gallons: float
    cost: float
    tank_before: float  # gallons, when it pulls off the road
    tank_after: float  # gallons, when it is back on the road
    order: str
    why_here: str
    choices: list[Pump]  # every listed station it could have picked instead
    reach: float  # the mile it could have got to without stopping here
    backup: Backup | None

    @property
    def why(self) -> str:
        return f"{self.order} {self.why_here}"


@dataclass(frozen=True)
class Option:
    """The least a number of stops can cost."""

    stops: int
    cost: float
    chosen: bool
    recommended: bool  # what comes out when nobody asks for a number of stops


@dataclass(frozen=True)
class Careless:
    """What a driver pays who never looks at the price, and fills up as late as the tank allows."""

    stops: int
    cost: float


@dataclass(frozen=True)
class FuelPlan:
    stops: list[Stop]
    options: list[Option]
    pumps: list[Pump]  # every listed station near the road
    careless: Careless | None  # None if there is nothing to compare
    arrives_with: float  # gallons
    notes: list[str]

    @property
    def cost(self) -> float:
        return round(sum((stop.cost for stop in self.stops), 0.0), 2)

    @property
    def gallons(self) -> float:
        return round(sum((stop.gallons for stop in self.stops), 0.0), 2)

    @property
    def price_paid(self) -> float | None:
        return self.cost / self.gallons if self.gallons else None

    @property
    def estimated_cost(self) -> float:
        """The part of the cost that is not from the price list."""
        return round(sum(stop.cost for stop in self.stops if not stop.pump.listed), 2)

    @property
    def usual_price(self) -> float | None:
        """The average of every listed station near the road."""
        return mean(pump.price for pump in self.pumps) if self.pumps else None

    @property
    def saved(self) -> float | None:
        return round(self.careless.cost - self.cost, 2) if self.careless else None


def plan_fuel(
    road: Road,
    prices: PriceList,
    truck: Truck,
    stop_cost: float = 0,
    stops: int | None = None,
    settle: bool = False,
) -> FuelPlan:
    """The cheapest stops along this road, when an extra stop has to save `stop_cost` dollars.

    `stops` asks for that many of them instead. `settle` means that nobody asked for this much
    fuel at the finish, so less will do if the listed stations can't provide it. A road without
    any gets an estimated stop, or a trip through California would come out as free.
    """
    listed = pumps = prices.along(road)
    notes: list[str] = []
    solver = _solver(road, pumps, truck)
    can_settle = settle and solver.farthest >= road.length
    if solver.farthest < solver.goal and not (listed and can_settle):
        pumps = listed + estimated_stops(road, listed, prices.averages)
        pumps.sort(key=lambda pump: pump.mile)
        solver = _solver(road, pumps, truck)
    if solver.farthest < solver.goal:
        if not can_settle:
            raise _impossible(road, pumps, truck, solver)
        most = _tenths(floor, solver.farthest - road.length + truck.reserve)
        truck = replace(truck, at_finish=most * settings.MILES_PER_GALLON)
        solver = _solver(road, pumps, truck)
        notes.append(_why_it_settles(road, listed, most))

    careless = solver.fill_when_low()
    plans = solver.for_each_count(solver.best().stops)  # More stops than that save nothing.
    costs = [_cost(plan, pumps) for plan in plans]
    estimates = [sum(not pumps[i].listed for i, _ in plan.buys) for plan in plans]

    # An option has as few estimates as possible, and saves at least a cent for its extra stops.
    worth_it: list[int] = []
    for i, cost in enumerate(costs):
        if estimates[i] == min(estimates) and (not worth_it or cost < costs[worth_it[-1]]):
            worth_it.append(i)
    recommended = min(worth_it, key=lambda i: costs[i] + stop_cost * plans[i].stops)
    chosen = recommended if stops is None else _with_this_many(stops, plans, notes)

    plan = plans[chosen]
    pumps = list(pumps)
    for i, _ in plan.buys:
        pumps[i] = named(pumps[i])
    if estimates[chosen]:
        notes.append(_what_is_estimated(estimates[chosen], listed))
    could_drive_on = truck.at_start - truck.reserve >= road.length
    if settle and could_drive_on and truck.at_finish == truck.at_start:
        notes.append(_why_it_stops_at_all(plan.stops))
    return FuelPlan(
        stops=_stops(plan, pumps, truck, solver, road.length),
        options=[
            Option(plans[i].stops, costs[i], i == chosen, i == recommended)
            for i in sorted({*worth_it, chosen})
        ],
        pumps=listed,
        careless=(
            Careless(careless.stops, _cost(careless, pumps))
            if plan.stops and len(pumps) == len(listed)
            else None
        ),
        arrives_with=(truck.at_finish if plan.stops else truck.at_start - road.length)
        / settings.MILES_PER_GALLON,
        notes=notes,
    )


def _with_this_many(stops: int, plans: list[Plan], notes: list[str]) -> int:
    """Which plan to take when somebody asks for a number of stops."""
    allowed = [i for i, plan in enumerate(plans) if plan.stops <= stops]
    if not allowed:
        fewest = plans[0].stops
        raise TripProblem(
            "too_few_stops",
            f"This trip takes at least {fewest} fuel stop{'s' * (fewest > 1)}. "
            f"Ask for {fewest} or more, or leave stops out.",
            422,
            field="stops",
        )
    has = plans[allowed[-1]].stops
    if stops and not has:
        notes.append("This trip needs no fuel stop, so this plan has none.")
    elif has < stops:
        notes.append(
            f"More than {has} stop{'s' * (has > 1)} would not save anything, so this plan has "
            f"{has}."
        )
    return allowed[-1]


def _solver(road: Road, pumps: list[Pump], truck: Truck) -> Solver:
    return Solver(
        miles=[pump.mile for pump in pumps],
        per_mile=[pump.price / settings.MILES_PER_GALLON for pump in pumps],
        detour=[pump.detour for pump in pumps],
        trip=road.length,
        truck=truck,
        penalty=[0 if pump.listed else AVOID for pump in pumps],
    )


def _bill(pump: Pump, bought: float) -> tuple[float, float]:
    """Gallons and dollars. The fuel for driving to the pump and back is bought there too."""
    gallons = round((bought + 2 * pump.detour) / settings.MILES_PER_GALLON, 2)
    return gallons, round(gallons * pump.price, 2)


def _cost(plan: Plan, pumps: list[Pump]) -> float:
    """What the driver really pays, which is whole cents at every stop."""
    return round(sum(_bill(pumps[i], bought)[1] for i, bought in plan.buys), 2)


def _stops(
    plan: Plan, pumps: list[Pump], truck: Truck, solver: Solver, length: float
) -> list[Stop]:
    """The plan in gallons and dollars, with the reason for every stop."""
    mpg = settings.MILES_PER_GALLON
    others = solver.without_each_stop(plan)
    lowest = min((pump.price for pump in pumps if pump.listed), default=0.0)
    stops: list[Stop] = []
    fuel, here, last = truck.at_start, 0.0, -1
    for (index, bought), other in zip(plan.buys, others, strict=True):
        number = len(stops) + 1
        pump = pumps[index]
        then = plan.buys[number][0] if number < plan.stops else None
        after = None if then is None else pumps[then]
        goal = length if then is None else solver.need[then]
        reach = here + fuel - truck.reserve
        gets_to = reach + bought
        choices = [
            pumps[i]
            for i in range(last + 1, len(pumps))
            if pumps[i].listed and solver.need[i] <= reach + 1e-6
        ]
        bill = _bill(pump, bought)
        fuel -= pump.mile - here
        here, last = pump.mile, index
        stops.append(
            Stop(
                number=number,
                pump=pump,
                gallons=bill[0],
                cost=bill[1],
                tank_before=fuel / mpg,
                tank_after=(fuel + bought) / mpg,
                order=order(pump, bill[0], after, gets_to, truck, lowest),
                why_here=why_here(pump, choices, after, gets_to, goal, truck),
                choices=choices,
                reach=reach,
                backup=_backup(index, plan, other, pumps),
            )
        )
        fuel += bought
    return stops


def _backup(station: int, plan: Plan, other: Plan | None, pumps: list[Pump]) -> Backup | None:
    if other is None or not all(pumps[i].listed for i, _ in other.buys):
        return None
    new = {i for i, _ in other.buys} - {i for i, _ in plan.buys}
    instead = min(new, key=lambda i: abs(pumps[i].mile - pumps[station].mile), default=None)
    return Backup(
        pump=None if instead is None else pumps[instead],
        costs_more=max(round(_cost(other, pumps) - _cost(plan, pumps), 2), 0),
    )


def _why_it_settles(road: Road, listed: list[Pump], most: float) -> str:
    if not listed:
        return (
            "The price list has no station near this road to fill up at, so it arrives with "
            f"{gallons(most)}."
        )
    return (
        f"The last listed station is {road.length - listed[-1].mile:.0f} miles before the finish, "
        f"so the most it can arrive with is {gallons(most)}."
    )


def _why_it_stops_at_all(count: int) -> str:
    what = "The stop replaces" if count == 1 else "The stops replace"
    return (
        f"You can get there without stopping. {what} the fuel you burn, so the total covers the "
        "whole trip."
    )


def _what_is_estimated(count: int, listed: list[Pump]) -> str:
    where = "on part of this road" if listed else "near this road"
    what = "one stop is an estimate" if count == 1 else f"{apnumber(count)} stops are estimates"
    return (
        f"The price list has no stations {where}, so {what}. Any truck stop nearby will do. The "
        "price is the average one for its state."
    )


def _impossible(road: Road, pumps: list[Pump], truck: Truck, solver: Solver) -> TripProblem:
    """Say which number has to change, and to what."""
    if not pumps:  # A short drive inside Washington, DC, or on an island.
        least = _tenths(ceil, road.length + truck.at_finish)
        return TripProblem(
            "not_enough_fuel",
            f"There is no station on this road. Start with at least {gallons(least)}.",
            422,
            field="start_gallons",
        )
    if solver.farthest < road.length:
        # The holes in the price list have estimated stops, so only the start can be to blame.
        first = int(solver.need.argmin())
        least = _tenths(ceil, solver.need[first] + truck.reserve)
        return TripProblem(
            "not_enough_fuel",
            f"The first station on this road is at mile {pumps[first].mile:.0f}. Start with at "
            f"least {gallons(least)} to get there.",
            422,
            field="start_gallons",
        )
    most = _tenths(floor, solver.farthest - road.length + truck.reserve)
    return TripProblem(
        "too_much_at_the_finish",
        f"The most it can arrive with is {gallons(most)}, because the last station is "
        f"{road.length - pumps[-1].mile:.0f} miles before the finish. Ask for less.",
        422,
        field="finish_gallons",
    )


def _tenths(round_to, miles: float) -> float:
    """Gallons for this many miles, to one decimal, rounded to the safe side."""
    return round_to(miles / settings.MILES_PER_GALLON * 10) / 10
