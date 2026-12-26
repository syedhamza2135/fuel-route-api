"""Trips near a border, with recorded answers from the routing services."""

import pytest

from planner.places import Location, find_place
from planner.problems import TripProblem
from planner.regions import points_abroad
from planner.routing import find_road

from .conftest import VALHALLA, recorded

pytestmark = pytest.mark.django_db

ROUND = "The quickest road goes through Canada. This one stays in the USA"


@pytest.mark.parametrize(
    ("recording", "start", "finish", "miles", "note"),
    [
        ("lynden_oroville", "Lynden, WA", "Oroville, WA", 332, f"{ROUND} and is 109 miles longer."),
        ("newport_caribou", "Newport, VT", "Caribou, ME", 424, f"{ROUND} and is 11 miles longer."),
    ],
)
def test_goes_round_canada(internet, recording, start, finish, miles, note):
    internet.has_roads(recording, f"{recording}_round")
    road, notes = find_road(find_place(start), find_place(finish))
    assert road.length == pytest.approx(miles, abs=1)
    assert len(points_abroad(road)) == 0
    assert notes == [note]
    assert len(internet.asked) == 2


def test_goes_round_canada_inside_maine(internet):
    """No single town on the way keeps this one in Maine, but truck routing does."""
    internet.has_roads("madawaska_bangor")
    internet.will_say(VALHALLA, recorded("madawaska_bangor_round_valhalla"))
    road, notes = find_road(find_place("Madawaska, ME"), find_place("Bangor, ME"))
    assert (road.source, road.length) == ("Valhalla", pytest.approx(215, abs=1))
    assert notes == [f"{ROUND}."]


@pytest.mark.parametrize(
    ("roads", "start", "finish", "abroad"),
    [
        (["angle_inlet_bemidji"], "Angle Inlet, MN", "Bemidji, MN", 36),
        (
            ["burlington_madawaska", "burlington_madawaska_round"],
            "Burlington, VT",
            "Madawaska, ME",
            350,
        ),
    ],
)
def test_says_so_when_there_is_no_good_way_round(internet, roads, start, finish, abroad):
    internet.has_roads(*roads)
    _, notes = find_road(find_place(start), find_place(finish))
    assert notes == [
        f"This road goes through Canada for {abroad} miles. No good road was found that stays in "
        "the USA."
    ]


def test_the_quickest_road_is_still_an_answer_when_the_second_call_fails(internet):
    internet.will_say("router.project-osrm.org", recorded("lynden_oroville_osrm"), None)
    internet.will_say(VALHALLA, None)
    road, notes = find_road(find_place("Lynden, WA"), find_place("Oroville, WA"))
    assert road.length == pytest.approx(223, abs=1)
    assert "goes through Canada for 204 miles" in notes[0]


def test_one_call_for_a_road_that_stays_in_the_usa(internet):
    internet.has_roads("dallas_houston")
    _, notes = find_road(find_place("Fort Worth, TX"), find_place("Houston, TX"))
    assert notes == []
    assert len(internet.asked) == 1


def test_a_trip_down_the_street_asks_nobody(internet):
    here = Location("here", 30.2672, -97.7431, "point")
    there = Location("there", 30.2680, -97.7440, "point")
    with pytest.raises(TripProblem, match="less than a mile apart"):
        find_road(here, there)
    assert internet.asked == []
