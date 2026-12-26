"""Whole trips over recorded roads, with the real prices."""

import subprocess
import sys
from statistics import mean

import pytest

from planner.models import Station
from planner.problems import TripProblem
from planner.trip import TripRequest, plan_trip
from planner.web.views import EXAMPLES

from .conftest import OSRM

pytestmark = pytest.mark.django_db


# What each example costs, what it saves, and the ID of every station it stops at. When a change
# in the code or the data moves one of these, that should be on purpose.
PLANS = (
    (878.63, 93.98, [35, 72445, 70026, 68368, 73101, 71712, 7132]),
    (66.28, 6.77, [63669]),
    (292.01, 25.87, [67395, 68368, 69085]),
    (111.41, 28.09, [71904]),
    (1014.17, 169.48, [72343, 3464, 66804, 4700, 68368, 6307, 6180, 70429, 71988]),
)


@pytest.mark.parametrize(("ends", "plan"), list(zip(EXAMPLES, PLANS, strict=True)))
def test_the_examples_never_wait_for_anyone(ends, plan, internet):
    """The front page offers these, so they have their road in the repo."""
    trip = plan_trip(TripRequest(*ends))
    assert trip.calls == internet.asked == []
    assert trip.road.source.startswith("OSRM, saved on")
    stations = [stop.pump.station.opis_id for stop in trip.fuel.stops]
    assert (trip.fuel.cost, trip.fuel.saved, stations) == plan


def test_a_new_trip_takes_one_call_and_the_next_one_none(internet):
    internet.has_roads("dallas_houston")
    first = plan_trip(TripRequest("Fort Worth, TX", "Houston, TX"))
    again = plan_trip(TripRequest("Fort Worth, TX", "Houston, TX", stop_cost=0))
    assert [server for server, _ in first.calls] == [OSRM]
    assert again.calls == []


def test_goes_round_canada():
    trip = plan_trip(TripRequest("Detroit, MI", "Buffalo, NY"))
    assert [state for state, *_ in trip.states] == ["MI", "OH", "PA", "NY"]
    assert trip.notes == [
        "The quickest road goes through Canada. This one stays in the USA and is 105 miles longer."
    ]


def test_where_the_price_list_is_empty_it_says_it_is_guessing(internet):
    """There are 8 stations in California, all in the far south-east."""
    internet.has_roads("san_francisco_los_angeles")
    trip = plan_trip(TripRequest("San Francisco, CA", "Los Angeles, CA"))
    (stop,) = trip.fuel.stops
    assert (stop.pump.listed, stop.pump.station.state) == (False, "CA")
    assert "average listed price in California" in stop.why
    in_california = Station.objects.filter(state="CA").values_list("price", flat=True)
    assert stop.pump.price == round(mean(in_california), 3)
    assert trip.notes[0].startswith("The price list has no stations near this road")
    assert trip.fuel.estimated_cost == trip.fuel.cost


def test_a_full_tank_gets_through_california_but_still_pays_for_the_rest(internet):
    """It could arrive with 12 gallons and buy nothing. Then the trip would look free."""
    internet.has_roads("san_francisco_los_angeles")
    trip = plan_trip(TripRequest("San Francisco, CA", "Los Angeles, CA", start_gallons=50))
    (stop,) = trip.fuel.stops
    assert not stop.pump.listed
    assert trip.fuel.arrives_with == 25
    assert trip.fuel.gallons == pytest.approx(trip.road.length / 10 - 25, abs=0.06)


def test_a_trip_that_needs_no_stop_says_why_it_has_one():
    """Unless somebody asked for this much fuel at the finish. Then they know."""
    ends = {"start": "Dallas, TX", "finish": "Houston, TX", "reserve_miles": 0}
    (note,) = plan_trip(TripRequest(**ends)).notes
    assert note.startswith("You can get there without stopping.")
    assert plan_trip(TripRequest(**ends, finish_gallons=25)).notes == []


def test_says_how_it_read_an_address(internet):
    internet.knows_addresses()
    internet.has_roads("dallas_houston")  # any road will do here
    trip = plan_trip(TripRequest("1701 Wynkoop St, Denver", "O'Hare Airport"))
    assert [note[:36] for note in trip.notes] == [
        "“1701 Wynkoop St, Denver” was read a",
        "“O'Hare Airport” was read as O'Hare "[:36],
    ]


def test_the_fuel_at_the_finish_follows_the_fuel_at_the_start():
    """A trip pays for what it burns, unless somebody says otherwise."""
    arrives = {
        (start, finish): plan_trip(
            TripRequest("Dallas, TX", "Houston, TX", start_gallons=start, finish_gallons=finish)
        ).fuel.arrives_with
        for start, finish in ((25, None), (10, None), (40, None), (25, 30), (25, 5))
    }
    assert arrives == pytest.approx(
        {(25, None): 25, (10, None): 10, (40, None): 25, (25, 30): 30, (25, 5): 5}
    )


def test_a_full_tank_gets_from_dallas_to_houston_without_a_stop():
    trip = plan_trip(TripRequest("Dallas, TX", "Houston, TX", start_gallons=50))
    assert (trip.fuel.stops, trip.fuel.cost) == ([], 0)
    assert trip.fuel.arrives_with == pytest.approx(50 - trip.road.length / 10)


def test_the_reserve_can_be_changed():
    def lowest(reserve):
        trip = plan_trip(TripRequest(*EXAMPLES[0], reserve_miles=reserve, stop_cost=0))
        return round(min(stop.tank_before for stop in trip.fuel.stops), 3)

    assert 0 <= lowest(0) < 2.5 <= lowest(25) < 10 <= lowest(100)


def test_says_which_end_of_the_trip_is_wrong():
    for request, field in (
        (TripRequest("Springfield", "Houston, TX"), "start"),
        (TripRequest("Dallas, TX", "Dalas, TX"), "finish"),
    ):
        with pytest.raises(TripProblem) as caught:
            plan_trip(request)
        assert caught.value.extra["field"] == field


def test_links_only_carry_what_is_not_the_default():
    plain = TripRequest("Dallas, TX", "Houston, TX", start_gallons=25, stop_cost=10)
    assert plain.as_query() == {"start": "Dallas, TX", "finish": "Houston, TX"}
    picky = TripRequest("Dallas, TX", "Houston, TX", stop_cost=0, stops=2)
    assert picky.as_query() == plain.as_query() | {"stop_cost": 0, "stops": 2}


def test_a_trip_does_not_load_what_it_does_not_need():
    """The docs generator and Django's test tools took a second of the first answer."""
    code = (
        "import sys, config.wsgi, django; from django.urls import resolve; resolve('/api/v1/trip');"
        "print([name for name in ('drf_spectacular', 'django.test', 'jsonschema')"
        " if name in sys.modules])"
    )
    loaded = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert loaded.stdout.strip() == "[]", loaded.stderr
