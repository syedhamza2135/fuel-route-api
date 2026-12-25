"""Whole trips over recorded roads, with the real prices."""

import numpy as np
import pytest

from planner.geometry import encode
from planner.problems import TripProblem
from planner.trip import Ask, plan_trip
from planner.web.views import EXAMPLES

pytestmark = pytest.mark.django_db

TRIPS = {
    "dallas_houston": ("Dallas, TX", "Houston, TX"),
    "chicago_denver": ("Chicago, IL", "Denver, CO"),
    "san_francisco_los_angeles": ("San Francisco, CA", "Los Angeles, CA"),
}


@pytest.fixture
def plan(internet):
    def plan(road, **choices):
        internet.has_roads(road)
        return plan_trip(Ask(*TRIPS[road], **choices))

    return plan


@pytest.mark.parametrize("road", TRIPS)
def test_the_truck_can_really_drive_it(plan, road):
    trip = plan(road)
    fuel, here = 25, 0
    for stop in trip.stops:
        fuel -= (stop.pump.mile - here) / 10
        here = stop.pump.mile
        assert fuel == pytest.approx(stop.tank_before)
        assert fuel >= 2.5 - 1e-6, "went into the reserve"
        fuel += stop.gallons - 2 * stop.pump.detour / 10
        assert fuel == pytest.approx(stop.tank_after)
        assert fuel + stop.pump.detour / 10 <= 50 + 1e-6, "more than the tank holds"
    assert fuel - (trip.road.length - here) / 10 == pytest.approx(25), "arrives as it left"


@pytest.mark.parametrize("road", TRIPS)
def test_the_money_adds_up(plan, road):
    trip = plan(road)
    assert trip.cost == pytest.approx(sum(s.gallons * s.pump.price for s in trip.stops), abs=0.02)
    # It pays for the miles on the road and the ones to each pump and back. Nothing else.
    off_the_road = sum(2 * stop.pump.detour for stop in trip.stops)
    assert trip.gallons == pytest.approx((trip.road.length + off_the_road) / 10)


def test_every_stop_is_near_the_road_and_says_why(plan):
    trip = plan("chicago_denver")
    assert [stop.number for stop in trip.stops] == [1, 2, 3]
    for stop in trip.stops:
        assert stop.pump.detour <= 5
        assert stop.pump in stop.choices
        assert stop.why.endswith(".")


def test_an_extra_stop_has_to_earn_its_place(plan):
    cheapest = plan("chicago_denver", stop_cost=0)
    assert len(cheapest.stops) == cheapest.options[-1].stops
    costs = [option.cost for option in cheapest.options]
    assert costs == sorted(costs, reverse=True), "more stops are only listed if they cost less"
    assert cheapest.cost == cheapest.options[-1].cost, "the list and the total agree to the cent"
    assert cheapest.cost < plan("chicago_denver", stop_cost=100).cost


def test_no_more_stops_than_allowed(plan):
    fewest = plan("chicago_denver").options[0].stops
    assert len(plan("chicago_denver", max_stops=fewest, stop_cost=0).stops) == fewest
    with pytest.raises(TripProblem) as caught:
        plan("chicago_denver", max_stops=fewest - 1)
    assert caught.value.code == "too_few_stops"


def test_no_stop_when_the_tank_covers_the_trip(plan):
    trip = plan("dallas_houston", start_gallons=50, finish_gallons=10)
    assert trip.stops == []
    assert trip.cost == 0


def test_where_the_price_list_is_empty_it_says_it_is_guessing(plan):
    """There are 8 stations in California, all in the far south-east."""
    trip = plan("san_francisco_los_angeles")
    assert [stop.pump.listed for stop in trip.stops] == [False]
    assert "estimate" in trip.notes[0]
    assert trip.stops[0].pump.station.state == "CA"


def test_goes_round_canada(internet):
    internet.has_roads("detroit_buffalo", "detroit_cleveland_buffalo")
    trip = plan_trip(Ask("Detroit, MI", "Buffalo, NY"))
    assert len(trip.calls) == 2
    assert [state for state, *_ in trip.states] == ["MI", "OH", "PA", "NY"]
    assert "105 miles longer" in trip.notes[0]


OSRM, VALHALLA = "router.project-osrm.org", "valhalla1.openstreetmap.de"


def test_the_same_trip_never_asks_twice(plan, internet):
    first = plan("dallas_houston")
    second = plan("dallas_houston", stop_cost=0)
    assert [server for server, _ in first.calls] == [OSRM]
    assert second.calls == []
    assert len(internet.asked) == 1


def test_another_router_steps_in(internet):
    # A straight line from Dallas to Oklahoma City. Valhalla writes six decimals, not five.
    line = np.linspace((32.78, -96.80), (35.47, -97.52), 7)
    leg = {"shape": encode(line, precision=6)}
    internet.will_say(OSRM, None)
    internet.will_say(VALHALLA, {"trip": {"legs": [leg], "summary": {"length": 206.0}}})
    trip = plan_trip(Ask("Dallas, TX", "Oklahoma City, OK"))
    assert trip.road.length == pytest.approx(206)
    assert [server for server, _ in trip.calls] == [OSRM, VALHALLA]


def test_says_so_when_every_router_is_down(internet):
    internet.will_say(OSRM, {"status": 502})
    internet.will_say(VALHALLA, None)
    with pytest.raises(TripProblem) as caught:
        plan_trip(Ask("Austin, TX", "Houston, TX"))
    assert (caught.value.code, caught.value.status) == ("routing_unavailable", 503)


@pytest.mark.parametrize("ends", EXAMPLES)
def test_the_examples_work_without_a_router_and_say_so(internet, ends):
    internet.will_say(OSRM, None)
    trip = plan_trip(Ask(*ends))
    assert trip.stops
    assert {server for server, _ in trip.calls} == {OSRM}
    assert "not answering" in trip.notes[-1]


def test_no_road(internet):
    internet.will_say(OSRM, {"status": 400, "code": "NoRoute"})
    with pytest.raises(TripProblem) as caught:
        plan_trip(Ask("Dallas, TX", "Houston, TX"))
    assert caught.value.code == "no_road"
