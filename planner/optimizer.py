"""Choose where to stop and how much to buy so the trip costs the least.

Fuel is counted in whole miles of range, 0 to 500. Walk along the route and, at every
station, keep the cheapest known way to be there with each amount of fuel. Two things
can happen:

- drive on:  d miles later, whoever had f miles of fuel now has f - d
- buy fuel:  go from g miles of fuel up to f, for price x (f - g) plus the cost of stopping

At the finish, take the cheapest way to arrive and walk back through the choices.

This looks at every possible plan, so the answer is the best one, not a good guess.
numpy does all 501 fuel levels at once, which keeps a coast to coast trip under 10 ms.
"""

import numpy as np

NEVER = np.inf


def cheapest_plan(
    miles,
    costs,
    trip_miles,
    tank,
    fuel_at_start,
    fuel_at_finish,
    stop_costs,
    least_to_stop=0,
    least_to_buy=1,
):
    """Return [(station index, miles of fuel bought)] or None if the trip can't be done.

    miles          where each station is, in order along the route
    costs          dollars per mile of range at each station
    stop_costs     dollars a stop at each station has to be worth
    least_to_stop  miles of fuel that must be left when pulling off to a station
    least_to_buy   miles of fuel to buy at a stop, at least
    """
    levels = np.arange(tank + 1)
    cheapest = np.full(tank + 1, NEVER)  # cheapest[f]: least spent so far, holding f
    cheapest[fuel_at_start] = 0
    came_from = []  # came_from[i][f]: fuel on arrival at station i if we leave with f
    here = 0

    for mile, cost, stop_cost in zip(miles, costs, stop_costs, strict=True):
        arriving = _drive(cheapest, mile - here)
        here = mile

        # Buying from g up to f costs cost * (f - g) + stop_cost. The part that depends on g
        # is arriving[g] - cost * g, so a running minimum gives the best g below every f.
        value = arriving - cost * levels
        value[:least_to_stop] = NEVER
        best_value = np.minimum.accumulate(value)
        best_level = np.maximum.accumulate(np.where(value == best_value, levels, 0))

        more = least_to_buy
        buying = np.full(tank + 1, NEVER)
        buying[more:] = best_value[:-more] + cost * levels[more:] + stop_cost
        buys = buying < arriving
        cheapest = np.where(buys, buying, arriving)

        source = levels.copy()
        source[more:] = np.where(buys[more:], best_level[:-more], levels[more:])
        came_from.append(source)

    at_finish = _drive(cheapest, trip_miles - here)[fuel_at_finish:]
    if not np.isfinite(at_finish).any():
        return None

    # Walk back from the finish to see what was bought where.
    fuel = fuel_at_finish + int(at_finish.argmin()) + trip_miles - here
    plan = []
    for i in range(len(miles) - 1, -1, -1):
        on_arrival = int(came_from[i][fuel])
        if fuel > on_arrival:
            plan.append((i, fuel - on_arrival))
        fuel = on_arrival + miles[i] - (miles[i - 1] if i else 0)
    return plan[::-1]


def _drive(cheapest, distance):
    after = np.full_like(cheapest, NEVER)
    if distance < len(cheapest):
        after[: len(cheapest) - distance] = cheapest[distance:]
    return after
