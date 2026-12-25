"""The optimizer against a solver too simple to be wrong, on trips small enough for it."""

from functools import cache
from math import inf

import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from planner.optimizer import Solver, Truck


@st.composite
def small_trips(draw):
    """Whole miles only, so that every possible purchase can be tried."""
    tank = draw(st.integers(5, 13))
    reserve = draw(st.integers(0, 2))
    trip = draw(st.integers(3, 32))
    stations = draw(
        st.lists(
            st.tuples(st.integers(0, trip), st.integers(20, 45), st.integers(0, 2)),
            min_size=1,
            max_size=6,
        )
    )
    miles, cents, detour = zip(*sorted(stations), strict=True)
    truck = Truck(tank, reserve, draw(st.integers(reserve, tank)), draw(st.integers(reserve, tank)))
    return miles, [c / 100 for c in cents], detour, trip, truck


def by_trying_everything(miles, per_mile, detour, trip, truck, closed=None):
    """The least cost for exactly 0, 1, 2... stops, from every purchase at every station."""

    @cache
    def onward(i, fuel, stops):
        """The least cost of finishing, standing on the road at station i with this fuel."""
        here = miles[i] if i >= 0 else 0
        last = i + 1 == len(miles)
        gap = (trip if last else miles[i + 1]) - here

        def drive_on(fuel, stops):
            left = fuel - gap
            if left < truck.reserve:
                return inf
            if last:
                return 0 if left >= truck.at_finish and not stops else inf
            return onward(i + 1, left, stops)

        best = drive_on(fuel, stops)
        if i >= 0 and stops and i != closed and fuel >= detour[i]:
            # Pulling off uses some fuel, and driving back uses the same again.
            for bought in range(1, truck.tank + 1):
                if fuel + bought + detour[i] > truck.tank:
                    break
                paid = per_mile[i] * (bought + 2 * detour[i])
                best = min(best, paid + drive_on(fuel + bought, stops - 1))
        return best

    return [onward(-1, truck.at_start, stops) for stops in range(len(miles) + 1)]


def can_be_driven(plan, miles, per_mile, detour, trip, truck):
    fuel, here, paid = truck.at_start, 0, 0
    for station, bought in plan.buys:
        fuel -= miles[station] - here
        here = miles[station]
        assert fuel >= truck.reserve - 1e-9, "ran into the reserve before the pump"
        assert fuel >= detour[station] - 1e-9, "ran dry on the way to the pump"
        assert bought > 0
        paid += per_mile[station] * (bought + 2 * detour[station])
        fuel += bought
        assert fuel + detour[station] <= truck.tank + 1e-9, "more than the tank holds"
    assert fuel - (trip - here) >= truck.at_finish - 1e-9
    assert paid == pytest.approx(plan.cost)
    return True


@settings(max_examples=600, deadline=None)
@given(small_trips())
def test_finds_the_same_costs_as_trying_everything(problem):
    costs = by_trying_everything(*problem)
    solver = Solver(*problem)
    possible = min(costs) < inf
    assert (solver.farthest >= solver.goal - 1e-9) == possible
    plans = solver.for_each_count(most=len(costs) - 1)
    assert bool(plans) == possible
    least = inf
    for stops, cost in enumerate(costs):
        found = next((plan for plan in plans if plan.stops == stops), None)
        if found:
            assert found.cost == pytest.approx(cost)
            assert found.cost < least
            assert can_be_driven(found, *problem)
        else:
            assert cost >= least - 1e-6, "left out a plan that saves money"
        least = min(least, cost)


@settings(max_examples=400, deadline=None)
@given(small_trips(), st.integers(0, 40))
def test_the_best_plan_weighs_every_stop(problem, cents):
    """There is no limit on the number of stops, and a stop's price is part of the choice."""
    costs = by_trying_everything(*problem)
    if min(costs) == inf:
        return
    stop_cost = cents / 100
    plan = Solver(*problem).best(stop_cost)
    assert can_be_driven(plan, *problem)
    least = min(cost + stop_cost * stops for stops, cost in enumerate(costs))
    assert plan.cost + stop_cost * plan.stops == pytest.approx(least)


@settings(max_examples=400, deadline=None)
@given(small_trips())
@example(((0, 1, 3, 3, 5), [0.21, 0.2, 0.2, 0.22, 0.23], (0,) * 5, 9, Truck(5, 1, 1, 1)))  # a tie
def test_knows_the_next_best_plan_for_every_stop(problem):
    if min(by_trying_everything(*problem)) == inf:
        return
    solver = Solver(*problem)
    plan = solver.for_each_count(most=len(problem[0]))[-1]
    for (station, _), other in zip(plan.buys, solver.without_each_stop(plan), strict=True):
        costs = by_trying_everything(*problem, closed=station)[: plan.stops + 1]
        if other is None:
            assert min(costs) == inf
        else:
            assert other.cost == pytest.approx(min(costs))
            assert other.stops <= plan.stops
            assert station not in [i for i, _ in other.buys]
            assert can_be_driven(other, *problem)


@settings(max_examples=400, deadline=None)
@given(small_trips())
def test_a_driver_who_ignores_prices_stops_least_and_never_pays_less(problem):
    costs = by_trying_everything(*problem)
    if min(costs) == inf:
        return
    plan = Solver(*problem).fill_when_low()
    assert can_be_driven(plan, *problem)
    fewest = next(stops for stops, cost in enumerate(costs) if cost < inf)
    assert plan.stops == fewest
    assert plan.cost >= costs[fewest] - 1e-9


HALF_TANK = Truck(tank=500, reserve=25, at_start=250, at_finish=250)


def test_fills_up_before_dear_fuel_and_buys_little_before_cheap_fuel():
    # 30 cents a mile at mile 100, 40 at mile 400, 25 at mile 700
    plan = Solver([100, 400, 700], [0.30, 0.40, 0.25], [0, 0, 0], 900, HALF_TANK).best()
    stops, bought = zip(*plan.buys, strict=True)
    assert stops == (0, 1, 2)
    # Arrives at 100 with 150 miles left and fills up. At 400 it has 200 left and needs 325 to
    # reach 700 with its reserve. There it buys what gets it to the finish with half a tank.
    assert bought == pytest.approx((350, 125, 425))


def test_no_stop_when_the_tank_already_holds_enough():
    full = Truck(tank=500, reserve=25, at_start=500, at_finish=100)
    solver = Solver([120], [0.30], [0], 400, full)
    for plan in (solver.best(), *solver.for_each_count(3), solver.fill_when_low()):
        assert (plan.cost, plan.buys) == (0, [])


@pytest.mark.parametrize("miles", [[10, 700], []])
def test_says_how_far_it_gets_when_no_plan_can_make_it(miles):
    solver = Solver(miles, [0.30] * len(miles), [0] * len(miles), 900, HALF_TANK)
    assert solver.for_each_count(5) == []
    assert solver.farthest == (485 if miles else 225) < solver.goal


def test_a_penalty_keeps_a_station_out_unless_there_is_no_other_way():
    trip = [50, 100], [0.30, 0.10], [0, 0], 300, HALF_TANK
    assert Solver(*trip, penalty=[0, 0]).best().buys == [(1, 300)]
    avoided = Solver(*trip, penalty=[0, 1000]).best()
    assert avoided.buys == [(0, 300)]
    assert Solver([100], [0.10], [0], 300, HALF_TANK, penalty=[1000]).best().cost == 30


def test_the_cheapest_plan_can_have_many_more_stops_than_the_shortest():
    """Every 50 miles fuel gets cheaper, so the cheapest plan stops everywhere."""
    miles = np.arange(0, 1500, 50)
    trip = miles, 0.5 - miles / 5000, np.zeros(len(miles)), 1500, HALF_TANK
    solver = Solver(*trip)
    best = solver.best()
    assert best.stops > solver.fill_when_low().stops + 20
    assert solver.for_each_count(best.stops)[-1].cost == pytest.approx(best.cost)
    assert solver.best(stop_cost=1000).stops == solver.fill_when_low().stops
