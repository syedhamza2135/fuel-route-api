"""From a road and a price list to fuel stops, on made-up roads.

The random trips check every number and every sentence of a plan against facts worked out here
from scratch, whatever the settings are.
"""

import re
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from planner.fuel import plan_fuel
from planner.geometry import Road
from planner.optimizer import Truck
from planner.problems import TripProblem
from planner.reasons import gallons
from planner.stations import PriceList

pytestmark = pytest.mark.django_db  # estimated stops are named after the nearest town

NUMBERS = ["One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]
MILES_PER_DEGREE_NORTH = 69.09
MILES_PER_DEGREE_EAST = 53.70  # at 39 degrees north


def road(miles):
    """Due east along the 39th parallel, from the western edge of Kansas."""
    lng = -102 + np.linspace(0, miles, 60) / MILES_PER_DEGREE_EAST
    return Road.from_points(np.column_stack((np.full(60, 39.0), lng)), miles)


def price_list(*stations):
    """Each is (mile, price) or (mile, price, miles off the road)."""
    return PriceList(
        [
            (
                number,
                f"Station {number}",
                "",
                "",
                f"Town {number}",
                "KS",
                39.0 + (off[0] if off else 0) / MILES_PER_DEGREE_NORTH,
                -102 + mile / MILES_PER_DEGREE_EAST,
                "store",
                price,
            )
            for number, (mile, price, *off) in enumerate(stations, 1)
        ]
    )


FAR_AWAY = (-5000, 3.0)  # a price list can't be empty


def truck(start=25, finish=25, reserve=25):
    return Truck(tank=500, reserve=reserve, at_start=start * 10, at_finish=finish * 10)


def prices_at(plan):
    return [(round(stop.pump.mile), stop.pump.price) for stop in plan.stops]


# --- Any trip, any settings -------------------------------------------------------------------


@st.composite
def questions(draw):
    length = draw(st.integers(2, 40) | st.integers(20, 1800))
    station = st.tuples(
        st.integers(0, length),
        st.integers(2500, 4500).map(lambda mills: mills / 1000),
        st.sampled_from((0, 0.5, 2, 4.8)),
    )
    reserve = draw(st.sampled_from((0, 10, 25, 60, 100)))
    gallons = st.integers(max(3, reserve // 10), 50)
    return {
        "length": length,
        "stations": draw(st.lists(station, max_size=60)),
        "reserve": reserve,
        "start": draw(gallons),
        "finish": draw(st.none() | gallons),
        "stop_cost": draw(st.sampled_from((0, 10, 75))),
        "stops": draw(st.none() | st.integers(0, 12)),
    }


def ask(length, stations, reserve, start, finish, stop_cost, stops):
    return {
        "road": road(length),
        "prices": price_list(FAR_AWAY, *stations),
        "truck": truck(start, min(start, 25) if finish is None else finish, reserve),
        "stop_cost": stop_cost,
        "stops": stops,
        "settle": finish is None,
    }


@settings(max_examples=500, deadline=None)
@given(questions())
@example(  # "Start with at least 9.3 gallons" once came out a hair too little.
    {
        "length": 102,
        "stations": [(83, 2.5, 0)],
        "reserve": 10,
        "start": 3,
        "finish": None,
        "stop_cost": 0,
        "stops": None,
    }
)
def test_every_plan_is_true_or_says_what_to_change(numbers):
    question = ask(**numbers)
    try:
        plan = plan_fuel(**question)
    except TripProblem as problem:
        check_the_advice(problem, question)
    else:
        check_the_driving(plan, question)
        check_the_money(plan, question)
        for stop in plan.stops:
            check_the_reason(stop, plan, question)


def check_the_advice(problem, question):
    """Do what the problem says, and it goes away."""
    number = float(re.search(r"(?:at least|with is) ([\d.]+)", problem.detail)[1])
    if problem.code == "too_few_stops":
        assert question["stops"] < number
        plan = plan_fuel(**question | {"stops": int(number)})
        assert len(plan.stops) == number
        return
    asked = question["truck"]
    if problem.code == "not_enough_fuel":
        assert asked.at_start < number * 10 <= 500
        changed = Truck(asked.tank, asked.reserve, number * 10, asked.at_finish)
    else:
        assert problem.code == "too_much_at_the_finish"
        assert 0 <= number * 10 < asked.at_finish
        changed = Truck(asked.tank, asked.reserve, asked.at_start, number * 10)
    try:
        plan_fuel(**question | {"truck": changed})
        next_problem = ""
    except TripProblem as raised:
        next_problem = raised.code
    assert next_problem != problem.code


def check_the_driving(plan, question):
    asked, length = question["truck"], question["road"].length
    fuel, here = asked.at_start / 10, 0
    for number, stop in enumerate(plan.stops, 1):
        assert stop.number == number
        off = stop.pump.detour
        assert 0.25 <= off <= 5
        assert 2 * off <= length, "drove further for fuel than for the trip"
        assert stop.pump.mile >= here
        fuel -= (stop.pump.mile - here) / 10
        here = stop.pump.mile
        assert fuel == pytest.approx(stop.tank_before)
        assert fuel >= asked.reserve / 10 - 1e-6, "went into the reserve"
        assert fuel >= off / 10 - 1e-6, "ran dry on the way to the pump"
        assert stop.gallons == pytest.approx(stop.tank_after - fuel + 2 * off / 10, abs=0.006)
        fuel = stop.tank_after
        assert fuel + off / 10 <= 50 + 1e-6, "more than the tank holds"
    left = fuel - (length - here) / 10
    assert left == pytest.approx(plan.arrives_with)
    if plan.stops and not question["settle"]:
        assert left == pytest.approx(asked.at_finish / 10), "arrives with what was asked for"
    elif question["settle"] and left < asked.at_finish / 10 - 1e-6:
        assert any("arrive" in note for note in plan.notes)


def check_the_money(plan, question):
    for stop in plan.stops:
        assert stop.cost == round(round(stop.gallons, 2) * round(stop.pump.price, 3), 2)
        if stop.backup:
            assert stop.backup.costs_more >= 0
            assert stop.backup.pump is None or stop.backup.pump.station != stop.pump.station
    assert plan.cost == round(sum(stop.cost for stop in plan.stops), 2)
    assert plan.gallons == round(sum(stop.gallons for stop in plan.stops), 2)
    assert plan.estimated_cost == round(
        sum(stop.cost for stop in plan.stops if not stop.pump.listed), 2
    )

    (chosen,) = [option for option in plan.options if option.chosen]
    (recommended,) = [option for option in plan.options if option.recommended]
    assert (chosen.stops, chosen.cost) == (len(plan.stops), plan.cost)
    if question["stops"] is None:
        assert chosen is recommended
        for option in plan.options:
            weighed = option.cost + question["stop_cost"] * option.stops
            assert plan.cost + question["stop_cost"] * len(plan.stops) <= weighed + 1e-9
    else:
        assert len(plan.stops) <= question["stops"]
        if len(plan.stops) < question["stops"]:
            why = "would not save anything" if plan.stops else "needs no fuel stop"
            assert any(why in note for note in plan.notes)
    listed = [option.cost for option in plan.options if option.stops >= recommended.stops]
    assert listed == sorted(listed, reverse=True), "more stops are only listed if they cost less"
    if plan.careless:
        assert plan.saved >= -0.05, "ignoring prices is never cheaper, but for rounding"
        assert plan.careless.stops <= len(plan.stops)


def check_the_reason(stop, plan, question):
    pump, asked = stop.pump, question["truck"]
    if not pump.listed:
        assert "no stations around here" in stop.why_here
        return
    last = plan.stops[stop.number - 2].pump.mile if stop.number > 1 else 0
    reach = pump.mile + stop.tank_before * 10 - asked.reserve
    gets_to = pump.mile + stop.tank_after * 10 - asked.reserve
    within = [p for p in plan.pumps if last <= p.mile <= reach + 1e-6]
    full = {p: p.mile + 500 - asked.reserve - p.detour for p in within}

    said = stop.why_here
    number = {word: i for i, word in enumerate(NUMBERS, 1)}
    if "The only" in said:
        assert len(stop.choices) == 1
    elif found := re.match(r"The cheapest of (\d+) stations", said):
        assert int(found[1]) == len(stop.choices) <= len(within)
        assert not [p for p in stop.choices if p.price < pump.price]
    elif found := re.match(r"(\w+) earlier stations? (?:is|are) cheaper, but ", said):
        cheaper = [p for p in stop.choices if p.price < pump.price]
        assert (number.get(found[1]) or int(found[1])) == len(cheaper)
        assert all(p.mile < pump.mile for p in cheaper)
        farthest = max(full[p] for p in cheaper)
        assert farthest < gets_to
        if "too far from the next stop" in said:
            assert farthest < plan.stops[stop.number].pump.mile + 5, "a detour is 5 miles at most"
        elif "too far from the finish" in said:
            assert stop.number == len(plan.stops)
            assert farthest < question["road"].length
        else:
            less = f"you’d arrive with less than {gallons(asked.at_finish / 10)}."
            is_last = stop.number == len(plan.stops)
            assert said.endswith(less if is_last else "a tank filled here lasts longer.")
            if is_last:
                assert farthest + asked.reserve - question["road"].length < asked.at_finish
    else:
        found = re.match(r"(\w+) of the (\d+) stations within reach (?:is|are) cheaper", said)
        cheaper = [p for p in stop.choices if p.price < pump.price]
        assert (number.get(found[1]) or int(found[1])) == len(cheaper) > 0
        assert int(found[2]) == len(stop.choices)

    check_the_order(stop, plan, asked)


def rounded(number):
    return float(Decimal(str(number)).quantize(Decimal("0.1"), ROUND_HALF_UP))


def check_the_order(stop, plan, asked):
    said, pump = stop.order, stop.pump
    assert stop.why == f"{said} {stop.why_here}"
    what = re.match(r"(Fill up|Buy (only )?([\d.]+) gallons?)\. ", said)
    assert (what[1] == "Fill up") == (stop.tank_after * 10 + pump.detour > 499.95)
    if what[3]:
        assert float(what[3]) == rounded(stop.gallons), "the page rounds it like this too"
    if stop.number == len(plan.stops):
        assert f"You’ll arrive with {rounded(plan.arrives_with):g} gallon" in said
        return

    after = plan.stops[stop.number]
    difference = after.pump.price - pump.price
    if what[2]:
        spare = after.tank_before * 10 - max(asked.reserve, after.pump.detour)
        assert abs(spare) < 0.1, "that was more than just enough"
        assert difference < 0
        assert stop.gallons < 25.01
    if "Nothing on this road is cheaper" in said:
        assert pump.price == min(p.price for p in plan.pumps)
        assert difference > 0
        return
    if "costs the same" in said:
        assert abs(difference) < 0.0051
    else:
        found = re.search(r"Fuel (?:is|costs) (?:\$([\d.]+)|(\d+)¢) (cheaper|more)", said)
        dollars, cents, way = found.groups()
        shown = float(dollars) * 100 if dollars else int(cents)
        assert shown == pytest.approx(abs(difference) * 100, abs=0.501)
        assert (way == "more") == (difference > 0)
    assert after.pump.station.city in said


# --- One of each sentence ---------------------------------------------------------------------


def test_fills_up_where_it_is_cheap_and_buys_little_where_it_is_dear():
    plan = plan_fuel(road(900), price_list((100, 3.0), (400, 4.0), (700, 2.5)), truck())
    assert prices_at(plan) == [(100, 3.0), (400, 4.0), (700, 2.5)]
    assert [stop.order for stop in plan.stops] == [
        "Fill up. Fuel costs $1.00 more in Town 2.",
        "Buy only 12.6 gallons. Fuel is $1.50 cheaper in Town 3.",
        "Buy 42.6 gallons. You’ll arrive with 25 gallons left.",
    ]


def test_says_how_many_it_chose_from():
    plan = plan_fuel(road(300), price_list((50, 3.2), (90, 3.1), (120, 3.3)), truck())
    assert plan.stops[0].why_here == "The cheapest of 3 stations within reach."


def test_a_dearer_station_can_be_the_right_one():
    """The truck leaves with a full tank, so it can't take on much fuel at mile 5."""
    near, far = (5, 3.0), (200, 3.1)
    plan = plan_fuel(road(640), price_list(near, far), truck(start=50, finish=3))
    assert prices_at(plan) == [far]
    assert plan.stops[0].why_here == (
        "One earlier station is cheaper, but too far from the finish."
    )
    plan = plan_fuel(road(640), price_list(near, far, (300, 3.2)), truck(start=50, finish=3))
    assert plan.stops[0].why_here == (
        "One earlier station is cheaper, but too far from the finish."
    )


def test_a_dearer_station_for_the_road_after_it():
    """There, filling up later saves gallons at the next stop, or makes it possible at all."""
    near, far = (5, 3.0), (200, 3.1)
    later = plan_fuel(road(800), price_list(near, far, (460, 3.5)), truck(start=50, finish=3))
    assert prices_at(later)[0] == far
    assert later.stops[0].why_here == (
        "One earlier station is cheaper, but a tank filled here lasts longer."
    )
    needed = plan_fuel(road(1100), price_list(near, far, (660, 3.5)), truck(start=50, finish=3))
    assert prices_at(needed)[0] == far
    assert needed.stops[0].why_here == (
        "One earlier station is cheaper, but too far from the next stop."
    )


def test_gallons_are_rounded_in_one_way():
    assert [gallons(number) for number in (36.15, 36.25, 0.96, 25.0)] == [
        "36.2 gallons",
        "36.3 gallons",
        "1 gallon",
        "25 gallons",
    ]


def test_cheaper_by_the_gallon_is_not_always_cheaper():
    # Four miles off the road and back costs more than the cent it saves.
    plan = plan_fuel(road(300), price_list((100, 3.01), (110, 3.0, 4)), truck())
    assert prices_at(plan) == [(100, 3.01)]
    assert plan.stops[0].why_here == (
        "One of the 2 stations within reach is cheaper by the gallon, but stopping here gives the "
        "lowest total."
    )


# --- Choices ----------------------------------------------------------------------------------

# The farther down the road, the cheaper. The cheapest plan stops at every station but the first,
# which is so close to the start that there is no need.
LADDER = price_list(*((mile, 4 - mile / 1000) for mile in range(50, 1000, 100)))


def test_an_extra_stop_has_to_earn_its_place():
    stops = {
        stop_cost: len(plan_fuel(road(1000), LADDER, truck(), stop_cost=stop_cost).stops)
        for stop_cost in (0, 2, 1000)
    }
    assert stops[0] == 9
    assert stops[1000] == 3
    assert 3 < stops[2] < 9


def test_the_last_option_is_the_cheapest_plan_there_is():
    shown = plan_fuel(road(1000), LADDER, truck(), stop_cost=10).options[-1]
    cheapest = plan_fuel(road(1000), LADDER, truck(), stop_cost=0)
    assert (shown.stops, shown.cost) == (len(cheapest.stops), cheapest.cost)


def test_asking_for_a_number_of_stops():
    asked = plan_fuel(road(1000), LADDER, truck(), stop_cost=1000, stops=4)
    assert len(asked.stops) == 4
    assert [option.stops for option in asked.options if option.chosen] == [4]
    assert [option.stops for option in asked.options if option.recommended] == [3]

    with pytest.raises(TripProblem, match="takes at least 3 fuel stops") as caught:
        plan_fuel(road(1000), LADDER, truck(), stops=2)
    assert (caught.value.code, caught.value.extra["field"]) == ("too_few_stops", "stops")

    many = plan_fuel(road(1000), LADDER, truck(), stops=40)
    assert len(many.stops) == 9
    assert many.notes == ["More than 9 stops would not save anything, so this plan has 9."]
    full = plan_fuel(road(240), price_list((100, 3.0)), truck(start=50, finish=25), stops=1)
    assert full.notes == ["This trip needs no fuel stop, so this plan has none."]


def test_knows_where_to_go_when_a_station_is_closed():
    """The next best plan is the plan for a price list without that station."""
    stations = [(200, 3.0), (210, 3.2), (600, 2.9), (605, 3.1)]
    plan = plan_fuel(road(800), price_list(*stations), truck())
    assert prices_at(plan) == [(200, 3.0), (600, 2.9)]
    for stop, closed, instead in zip(plan.stops, (0, 2), ((210, 3.2), (605, 3.1)), strict=True):
        without = [station for station in stations if station != stations[closed]]
        other = plan_fuel(road(800), price_list(*without), truck(), stops=2)
        assert (round(stop.backup.pump.mile), stop.backup.pump.price) == instead
        assert stop.backup.costs_more == pytest.approx(other.cost - plan.cost, abs=0.001)

    only = plan_fuel(road(300), price_list((100, 3.0)), truck()).stops[0]
    assert only.backup is None


def test_compares_with_a_driver_who_ignores_prices():
    plan = plan_fuel(road(300), price_list((100, 3.0), (220, 3.5)), truck())
    assert prices_at(plan) == [(100, 3.0)]
    assert plan.careless.stops == 1
    assert plan.usual_price == 3.25
    assert plan.saved == pytest.approx(0.5 * plan.gallons, abs=0.01), "it waits until mile 220"


# --- Too little fuel, and holes in the price list ---------------------------------------------


BUYS_IT_BACK = (
    "You can get there without stopping. The stop replaces the fuel you burn, so the total covers "
    "the whole trip."
)


def test_a_road_without_a_listed_station_still_has_a_total():
    plan = plan_fuel(road(150), price_list(FAR_AWAY), truck(), settle=True)
    (stop,) = plan.stops
    assert not stop.pump.listed
    assert plan.gallons == pytest.approx(15.05), "150 miles, and half a mile for the detour"
    assert plan.cost == pytest.approx(15.05 * 3)
    assert plan.arrives_with == 25
    assert plan.notes == [
        "The price list has no stations near this road, so one stop is an estimate. Any truck "
        "stop nearby will do. The price is the average one for its state.",
        BUYS_IT_BACK,
    ]


def test_a_place_without_any_price_has_no_total():
    """Washington, DC isn't in the price list, so there is not even an average."""
    washington = Road.from_points(np.array([(38.90, -77.04), (38.91, -77.01)]), 3)
    plan = plan_fuel(washington, price_list(FAR_AWAY), truck(), settle=True)
    assert plan.stops == []
    assert plan.arrives_with == pytest.approx(24.7)
    assert plan.notes == [
        "The price list has no station near this road to fill up at, so it arrives with 24.7 "
        "gallons."
    ]
    assert (plan.cost, plan.gallons, plan.price_paid, plan.saved) == (0, 0, None, None)


def test_says_why_a_short_trip_stops_at_all():
    prices = price_list((100, 3.0))
    assert plan_fuel(road(224), prices, truck(), settle=True).notes == [BUYS_IT_BACK]
    assert plan_fuel(road(226), prices, truck(), settle=True).notes == [], "it has to stop"
    assert plan_fuel(road(224), prices, truck()).notes == [], "asked to arrive with this much"
    full = plan_fuel(road(300), prices, truck(start=50), settle=True)
    assert (len(full.stops), full.notes) == (1, []), "this stop buys less than it burns"

    small_tank = Truck(tank=100, reserve=0, at_start=95, at_finish=95)
    both = plan_fuel(road(90), price_list((20, 2.0), (89, 3.0)), small_tank, settle=True)
    assert len(both.stops) == 2
    assert both.notes == [BUYS_IT_BACK.replace("The stop replaces", "The stops replace")]


def test_nobody_drives_further_for_fuel_than_for_the_trip():
    prices = price_list((2, 1.0, 4), (3, 3.5, 1.4))
    assert prices_at(plan_fuel(road(9), prices, truck(), settle=True)) == [(2, 1.0)]
    assert prices_at(plan_fuel(road(3), prices, truck(), settle=True)) == [(3, 3.5)]


def test_arrives_with_less_when_the_last_station_is_far_from_the_finish():
    prices = price_list((20, 3.0))
    plan = plan_fuel(road(400), prices, truck(), settle=True)
    assert plan.arrives_with == pytest.approx(11.9)
    assert plan.notes == [
        "The last listed station is 380 miles before the finish, so the most it can arrive with "
        "is 11.9 gallons."
    ]


def test_estimates_a_stop_only_where_it_has_to():
    plan = plan_fuel(road(700), price_list(FAR_AWAY, (690, 3.2)), truck())
    assert [stop.pump.listed for stop in plan.stops] == [False, True]
    made_up = plan.stops[0].pump
    assert made_up.price == 3.1, "the average of the state"
    assert made_up.station.located == "estimate"
    assert re.match(r"Any truck stop near \w+", made_up.station.name)
    assert plan.notes[0].startswith(
        "The price list has no stations on part of this road, so one stop is "
    )
    assert (plan.careless, plan.saved) == (None, None), "nobody knows what the others would pay"

    reachable = price_list(FAR_AWAY, (150, 3.0), (580, 3.0))
    plan = plan_fuel(road(700), reachable, truck())
    assert all(stop.pump.listed for stop in plan.stops), "430 miles fit in one tank"
    assert plan.notes == []


def test_an_extra_stop_beats_an_extra_estimate():
    """Two stops would do here, but only if both were made up."""
    prices = price_list(FAR_AWAY, (300, 4.0), (710, 4.0))
    plan = plan_fuel(road(720), prices, truck())
    assert [stop.pump.listed for stop in plan.stops] == [False, True, True]
    assert [option.stops for option in plan.options] == [3]


def test_a_road_without_any_station_is_all_estimates():
    plan = plan_fuel(road(600), price_list(FAR_AWAY), truck())
    assert plan.stops
    assert plan.pumps == []
    assert plan.estimated_cost == plan.cost
    assert plan.notes[0].startswith("The price list has no stations near this road, so")


def test_repeated_prices_count_a_station_once():
    prices = price_list((0, 3.0), (10, 3.5), (20, 4.0))
    assert prices.averages == {"KS": 3.5}


def test_a_road_too_short_or_too_odd_to_estimate_anything():
    """An island and a city without any listed station."""
    key_west = Road.from_points(np.array([(24.5551, -81.7800), (24.5701, -81.7500)]), 3)
    washington = Road.from_points(np.array([(38.90, -77.04), (38.91, -77.01)]), 3)
    for short_road in (key_west, washington):
        with pytest.raises(TripProblem) as caught:
            plan_fuel(short_road, price_list(FAR_AWAY), truck(start=3, finish=20))
        assert caught.value.code == "not_enough_fuel"
        assert "Start with at least 20.3 gallons" in caught.value.detail
