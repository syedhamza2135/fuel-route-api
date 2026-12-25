"""The optimizer against a solver too simple to be wrong, on trips small enough for it."""

from functools import cache
from math import inf

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from planner.optimizer import Truck, cheapest_plans


@st.composite
def small_trips(draw):
    """Whole miles only, so that every possible purchase can be tried."""
    tank = draw(st.integers(5, 13))
    reserve = draw(st.integers(0, 2))
    trip = draw(st.integers(3, 32))
    stations = draw(
        st.lists(
            st.tuples(st.integers(0, trip), st.integers(20, 45), st.integers(0, min(reserve, 1))),
            min_size=1,
            max_size=6,
        )
    )
    miles, cents, detour = zip(*sorted(stations), strict=True)
    truck = Truck(tank, reserve, draw(st.integers(reserve, tank)), draw(st.integers(reserve, tank)))
    return miles, [c / 100 for c in cents], detour, trip, truck


def by_trying_everything(miles, per_mile, detour, trip, truck):
    """{number of stops: least cost}, from every purchase at every station."""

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
        if i >= 0 and stops:
            # Pulling off uses some fuel, and driving back uses the same again.
            for bought in range(1, truck.tank + 1):
                if fuel + bought + detour[i] > truck.tank:
                    break
                paid = per_mile[i] * (bought + 2 * detour[i])
                best = min(best, paid + drive_on(fuel + bought, stops - 1))
        return best

    costs, least = {}, inf
    for stops in range(len(miles) + 1):
        cost = onward(-1, truck.at_start, stops)
        if cost < least - 1e-9:
            costs[stops] = least = cost
    return costs


@settings(max_examples=600, deadline=None)
@given(small_trips())
def test_finds_the_same_costs_as_trying_everything(problem):
    plans = cheapest_plans(*problem)
    assert {plan.stops: pytest.approx(plan.cost) for plan in plans} == by_trying_everything(
        *problem
    )


@settings(max_examples=600, deadline=None)
@given(small_trips())
def test_every_plan_can_be_driven(problem):
    miles, per_mile, detour, trip, truck = problem
    for plan in cheapest_plans(*problem):
        fuel, here, paid = truck.at_start, 0, 0
        for station, bought in plan.buys:
            fuel -= miles[station] - here
            here = miles[station]
            assert fuel >= truck.reserve - 1e-9, "ran into the reserve before the pump"
            assert bought > 0
            paid += per_mile[station] * (bought + 2 * detour[station])
            fuel += bought
            assert fuel + detour[station] <= truck.tank + 1e-9, "more than the tank holds"
        assert fuel - (trip - here) >= truck.at_finish - 1e-9
        assert paid == pytest.approx(plan.cost)


HALF_TANK = Truck(tank=500, reserve=25, at_start=250, at_finish=250)


def test_fills_up_before_dear_fuel_and_buys_little_before_cheap_fuel():
    # 30 cents a mile at mile 100, 40 at mile 400, 25 at mile 700
    (plan,) = cheapest_plans([100, 400, 700], [0.30, 0.40, 0.25], [0, 0, 0], 900, HALF_TANK)
    stops, bought = zip(*plan.buys, strict=True)
    assert stops == (0, 1, 2)
    # Arrives at 100 with 150 miles left and fills up. At 400 it has 200 left and needs 325 to
    # reach 700 with its reserve. There it buys what gets it to the finish with half a tank.
    assert bought == pytest.approx((350, 125, 425))


def test_no_stop_when_the_tank_already_holds_enough():
    full = Truck(tank=500, reserve=25, at_start=500, at_finish=100)
    (plan,) = cheapest_plans([120], [0.30], [0], 400, full)
    assert (plan.cost, plan.buys) == (0, [])


def test_says_so_when_no_plan_can_make_it():
    assert cheapest_plans([10, 700], [0.30, 0.30], [0, 0], 900, HALF_TANK) == []
    assert cheapest_plans([], [], [], 900, HALF_TANK) == []


def test_more_stops_are_only_listed_when_they_save_money():
    plans = cheapest_plans(
        range(0, 2800, 7),
        [0.30 + (i * 37 % 100) / 1000 for i in range(400)],
        [0.2] * 400,
        2800,
        HALF_TANK,
    )
    costs = [plan.cost for plan in plans]
    stops = [plan.stops for plan in plans]
    assert costs == sorted(costs, reverse=True)
    assert stops == sorted(set(stops))
