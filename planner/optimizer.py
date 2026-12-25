"""The cheapest places to fuel along a road, for every number of stops worth making.

Think of the fuel on board as reach: how far down the road it gets the truck before the tank is
down to its reserve. Driving does not change your reach. Only buying does.

A cheapest plan never needs to buy an odd amount. If the next stop is dearer, fill up. If it is
cheaper, buy just enough to get there. (Khuller, Malekian and Mestre prove it in "To Fill or Not
to Fill: The Gas Station Problem".) So at any point there are only about two amounts per station
worth trying, not every drop from empty to full, and trying all of them takes milliseconds.

Nothing here knows about Django, maps or towns. It is numbers in, numbers out.
"""

from dataclasses import dataclass

import numpy as np

EXTRA_STOPS = 6  # how far past the fewest possible stops to keep looking for savings


@dataclass(frozen=True)
class Truck:
    """Fuel is measured in the miles it is good for."""

    tank: float
    reserve: float  # never pull off with less than this
    at_start: float
    at_finish: float


@dataclass(frozen=True)
class Plan:
    cost: float  # dollars, including the fuel to drive to each pump and back
    buys: list[tuple[int, float]]  # (which station, miles of fuel bought for the road)

    @property
    def stops(self) -> int:
        return len(self.buys)


def cheapest_plans(miles, per_mile, detour, trip: float, truck: Truck, fee=0) -> list[Plan]:
    """The cheapest plan for each number of stops, leaving out any that a shorter plan beats.

    For each station, in the order the truck passes them: `miles` from the start, dollars for a
    mile's fuel, the miles from the road to the pump, and any dollars charged just for stopping.
    An empty list means the truck can't make it.
    """
    miles, per_mile, detour = (np.asarray(x, dtype=float) for x in (miles, per_mile, detour))
    fee = 2 * detour * per_mile + fee  # driving to the pump and back is part of every stop
    usable = truck.tank - truck.reserve
    begin = truck.at_start - truck.reserve
    goal = trip + truck.at_finish - truck.reserve
    if begin >= goal:
        return [Plan(0.0, [])]

    # Every reach worth having: what it starts with, just enough for a station or the finish, or
    # a full tank. A full tank is a little less far when the pump is off the road.
    full = miles + usable - detour
    reach = np.unique(np.concatenate(([begin, goal], miles, full)))
    reach = reach[reach <= goal]
    low = np.searchsorted(reach, miles)  # any less and the truck never got to this station
    high = np.searchsorted(reach, full, side="right")

    # spent[k, r] is the least money that gets the truck this far with k stops and reach r.
    most = int(np.ceil((goal - begin) / usable)) + EXTRA_STOPS
    spent = np.full((most + 1, len(reach)), np.inf)
    spent[0, np.searchsorted(reach, begin)] = 0
    before = []
    for i in range(len(miles)):
        here = spent[:, low[i] : high[i]]
        before.append(here.copy())
        # Going from reach g up to r costs the fuel between them. Taking the running minimum
        # over g finds the best place to come from for every r in one go.
        fuel = per_mile[i] * (reach[low[i] : high[i]] - miles[i])
        buy = np.minimum.accumulate(here[:-1] - fuel, axis=1)
        buy += fuel + fee[i]
        np.minimum(here[1:], buy, out=here[1:])

    plans: list[Plan] = []
    for stops, cost in enumerate(spent[:, -1]):
        if cost < (plans[-1].cost - 1e-6 if plans else np.inf):
            plans.append(Plan(float(cost), _retrace(stops, cost, before, reach, low, per_mile)))
    return plans


def _retrace(stops, cost, before, reach, low, per_mile):
    """Walk back from the finish to find what was bought where."""
    buys = []
    at = len(reach) - 1
    for i in range(len(before) - 1, -1, -1):
        spot = at - low[i]
        # The fuel was bought here if having this much was dearer before this station.
        if stops and 0 <= spot < before[i].shape[1] and before[i][stops, spot] > cost:
            stops -= 1
            came_with = before[i][stops, : spot + 1]
            spot = int((came_with - per_mile[i] * reach[low[i] : at + 1]).argmin())
            buys.append((i, float(reach[at] - reach[low[i] + spot])))
            at, cost = low[i] + spot, came_with[spot]
    return buys[::-1]
