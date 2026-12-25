"""The cheapest places to fuel along a road.

Think of the fuel on board as reach: how far down the road it gets the truck before the tank is
down to its reserve. Driving does not change your reach. Only buying does.

A cheapest plan never needs to buy an odd amount. If the next stop is dearer, fill up. If it is
cheaper, buy just enough to get there. (Khuller, Malekian and Mestre prove it in "To Fill or Not
to Fill: The Gas Station Problem".) So there are only about two reaches per station worth trying,
not every drop from empty to full, and trying all of them takes milliseconds.

Nothing here knows about Django, maps or towns. It is numbers in, numbers out, and fuel is
measured in the miles it is good for.
"""

from dataclasses import dataclass
from functools import cached_property

import numpy as np


@dataclass(frozen=True)
class Truck:
    tank: float
    reserve: float  # never pull off the road with less than this
    at_start: float
    at_finish: float


@dataclass(frozen=True)
class Plan:
    cost: float  # dollars, including the fuel to drive to each pump and back
    buys: list[tuple[int, float]]  # (which station, miles of fuel bought for the road)

    @property
    def stops(self) -> int:
        return len(self.buys)


class Solver:
    """One trip, ready to be asked for plans."""

    def __init__(self, miles, per_mile, detour, trip: float, truck: Truck, penalty=0):
        """For each station, in the order the truck passes them: `miles` from the start, dollars
        for a mile's fuel, and the miles from the road to the pump. A `penalty` in dollars makes
        a station something to avoid. It never shows up in what a plan costs.
        """
        miles, per_mile, detour = (np.asarray(x, dtype=float) for x in (miles, per_mile, detour))
        self.per_mile, self.detour = per_mile, detour
        # The least reach that lets the truck stop here, and the reach of a full tank from here.
        # A full tank gets a little less far when the pump is off the road. All are rounded to a
        # millionth of a mile, so that just enough fuel never comes out a hair too short.
        self.need = np.round(miles + np.maximum(detour - truck.reserve, 0), 6)
        self.full = np.round(miles + truck.tank - truck.reserve - detour, 6)
        self.goal = round(trip + truck.at_finish - truck.reserve, 6)
        self.begin = min(round(truck.at_start - truck.reserve, 6), self.goal)

        # Every reach worth having: what it starts with, just enough for a station or the finish,
        # or a full tank.
        reach = np.unique(np.concatenate(([self.begin, self.goal], self.need, self.full)))
        reach = reach[(reach >= self.begin) & (reach <= self.goal)]
        self._line = _Line(
            reach,
            low=np.searchsorted(reach, self.need),
            high=np.searchsorted(reach, self.full, side="right"),
            per_mile=per_mile,
            fee=2 * detour * per_mile + penalty,  # every stop includes driving to the pump and back
        )

    @cached_property
    def farthest(self) -> float:
        """The most reach that any amount of money can buy. Under `goal`, there is no plan."""
        at = self.begin
        for need, full in zip(self.need, self.full, strict=True):
            if need <= at:
                at = max(at, full)
        return float(at)

    def best(self, stop_cost: float = 0) -> Plan:
        """The cheapest plan there is, with any number of stops, if each one costs this much."""
        table = _Table(self._line, stop_cost=stop_cost)
        return self._plan(table.buys())

    def for_each_count(self, most: int) -> list[Plan]:
        """The cheapest plan for each number of stops, leaving out any that a shorter one beats."""
        table = _Table(self._line, stops=most)
        plans, least = [], np.inf
        for stops, cost in enumerate(table.spent[:, -1]):
            if cost < least - 1e-6:
                plans.append(self._plan(table.buys(stops)))
                least = cost
        return plans

    def fill_when_low(self) -> Plan:
        """What a driver does who never looks at the price: fill up as late as the tank allows.

        No plan has fewer stops than this one.
        """
        buys, at, last = [], self.begin, -1
        while at < self.goal:
            ahead = np.flatnonzero(self.need[last + 1 :] <= at) + last + 1
            last = int(ahead[self.full[ahead].argmax()])
            to = min(self.full[last], self.goal)
            buys.append((last, float(to - at)))
            at = to
        return self._plan(buys)

    def without_each_stop(self, plan: Plan) -> list[Plan | None]:
        """For each stop, the cheapest plan that leaves its station out and has no more stops.

        Driving from the start says what it costs to get to that station. Driving from the finish
        says what it costs to go on from there. The cheapest way to join the two is the answer.
        """
        last = len(self.need) - 1
        stations = [station for station, _ in plan.buys]
        there = _Table(self._line, stops=plan.stops, keep=stations)
        back = _Table(self._line.mirrored(), stops=plan.stops, keep=[last - i for i in stations])
        plans: list[Plan | None] = []
        for station in stations:
            onward = back.kept[last - station][::-1, ::-1]
            total = there.kept[station] + onward
            stops, spot = divmod(int(total.argmin()), total.shape[1])
            if total[stops, spot] == np.inf:
                plans.append(None)
                continue
            before = there.buys(stops, spot, station)
            after = back.buys(plan.stops - stops, total.shape[1] - 1 - spot, last - station)
            plans.append(self._plan(before + [(last - i, bought) for i, bought in after[::-1]]))
        return plans

    def _plan(self, buys) -> Plan:
        cost = sum(self.per_mile[i] * (bought + 2 * self.detour[i]) for i, bought in buys)
        return Plan(float(cost), buys)


@dataclass(frozen=True)
class _Line:
    """The road as the table sees it: every reach worth having, and what each station can sell."""

    reach: np.ndarray
    low: np.ndarray  # the first reach that lets the truck stop at each station
    high: np.ndarray  # one past the reach of a full tank
    per_mile: np.ndarray
    fee: np.ndarray

    def mirrored(self):
        """The same road from the finish back to the start, where fuel bought is reach given up."""
        size = len(self.reach)
        return _Line(
            -self.reach[::-1],
            low=size - self.high[::-1],
            high=size - self.low[::-1],
            per_mile=self.per_mile[::-1],
            fee=self.fee[::-1],
        )


class _Table:
    """The least money that every reach can be had for, updated at each station in turn.

    Row k is for at most k stops. Without `stops` there is one row, for any number of them.
    """

    def __init__(self, line: _Line, stops: int | None = None, stop_cost: float = 0, keep=()):
        self.line = line
        self.spent = spent = np.full((1 if stops is None else stops + 1, len(line.reach)), np.inf)
        spent[:, 0] = 0
        # One more stop is what turns a row into the next.
        fewer, more = (spent, spent) if stops is None else (spent[:-1], spent[1:])
        self.before = []  # what each station found when the truck got there
        self.kept = {}  # the whole table, just before these stations
        for i, (low, high) in enumerate(zip(line.low, line.high, strict=True)):
            if i in keep:
                self.kept[i] = spent.copy()
            self.before.append(spent[:, low:high].copy())
            # Going from reach g up to r costs the fuel between them. Taking the running minimum
            # over g finds the best place to come from for every r in one go.
            fuel = line.per_mile[i] * line.reach[low:high]
            buy = np.minimum.accumulate(fewer[:, low:high] - fuel, axis=1) + fuel
            buy += line.fee[i] + stop_cost
            here = more[:, low:high]
            np.minimum(here, buy, out=here)

    def buys(self, row=0, spot=-1, before: int | None = None) -> list[tuple[int, float]]:
        """Walk back from a reach to find what was bought where."""
        line, buys = self.line, []
        found = self.spent if before is None else self.kept[before]
        spot = range(len(line.reach))[spot]
        owed = found[row, spot]
        for i in reversed(range(len(self.before) if before is None else before)):
            low = line.low[i]
            had = self.before[i]
            if not low <= spot < low + had.shape[1] or had[row, spot - low] <= owed + 1e-9:
                continue  # it came here with this much, so nothing was bought
            row = max(row - 1, 0)
            came_with = had[row, : spot - low + 1]
            best = int((came_with - line.per_mile[i] * line.reach[low : spot + 1]).argmin())
            buys.append((i, float(line.reach[spot] - line.reach[low + best])))
            spot, owed = low + best, came_with[best]
        return buys[::-1]
