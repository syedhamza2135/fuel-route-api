"""Other people's servers can be slow, down or wrong. A trip should survive most of that."""

import json

import numpy as np
import pytest
import urllib3

from planner import clients
from planner.geometry import encode
from planner.problems import TripProblem

from .conftest import NOMINATIM, OSRM, PHOTON, VALHALLA

AUSTIN, HOUSTON, SEATTLE = (30.26715, -97.74306), (29.76328, -95.36327), (47.60621, -122.33207)

# A straight line from Austin to Houston. Valhalla writes six decimals, not five.
LINE = np.linspace(AUSTIN, HOUSTON, 7)
VALHALLA_ROAD = {
    "trip": {"legs": [{"shape": encode(LINE, precision=6)}], "summary": {"length": 162.0}}
}


def test_one_call_the_first_time_and_none_after_that(internet):
    internet.has_roads("dallas_houston")
    with clients.outside_calls() as calls:
        road = clients.fetch_road(AUSTIN, HOUSTON)
        assert clients.fetch_road(AUSTIN, HOUSTON).length == road.length
    assert [server for server, _ in calls] == [OSRM]
    assert road.length == pytest.approx(240, abs=1)
    assert road.source == "OSRM"


@pytest.mark.parametrize(
    "answer", [None, (502, {}), (429, {}), (200, {"code": "Ok"}), (200, []), (200, "?")]
)
def test_another_router_steps_in(internet, answer):
    internet.will_say(OSRM, answer)
    internet.will_say(VALHALLA, VALHALLA_ROAD)
    road = clients.fetch_road(AUSTIN, HOUSTON)
    assert (road.source, road.length) == ("Valhalla", pytest.approx(162))
    assert road.points[0] == pytest.approx(AUSTIN, abs=1e-5)
    assert road.points[-1] == pytest.approx(HOUSTON, abs=1e-5)


def test_asks_osrm_the_way_it_understands(internet):
    internet.has_roads("dallas_houston")
    clients.fetch_road(AUSTIN, SEATTLE, HOUSTON)
    points = internet.urls[0].rsplit("/", 1)[1]
    assert points == "-97.74306,30.26715;-122.33207,47.60621;-95.36327,29.76328", "longitude first"


def test_asks_valhalla_the_way_it_understands(internet):
    internet.will_say(OSRM, None)
    internet.will_say(VALHALLA, VALHALLA_ROAD)
    clients.fetch_road(AUSTIN, HOUSTON)
    question = internet.asked[-1][1]["json"]
    assert " " not in question, "a space would arrive as a plus sign"
    assert json.loads(question)["locations"][0] == {"lat": 30.26715, "lon": -97.74306}


@pytest.mark.parametrize("failure", [None, (503, {})])
def test_a_server_that_fails_is_left_alone_for_a_while(internet, failure):
    internet.will_say(OSRM, failure)
    internet.will_say(VALHALLA, VALHALLA_ROAD)
    clients.fetch_road(AUSTIN, HOUSTON)
    clients.fetch_road(HOUSTON, AUSTIN)
    assert [server for server, _ in internet.asked] == [OSRM, VALHALLA, VALHALLA]


def test_says_so_when_nobody_answers(internet):
    internet.will_say(OSRM, None)
    internet.will_say(VALHALLA, None)
    with pytest.raises(TripProblem) as caught:
        clients.fetch_road(AUSTIN, HOUSTON)
    assert (caught.value.code, caught.value.status) == ("routing_unavailable", 503)


def test_a_lookup_that_failed_does_not_mean_there_is_no_such_place(internet):
    internet.will_say(PHOTON, None)
    internet.will_say(NOMINATIM, None)
    for _ in range(2):  # by the second time an empty answer could have been remembered
        with pytest.raises(TripProblem) as caught:
            clients.find_address("1701 Wynkoop St, Denver")
        assert caught.value.code == "address_lookup_unavailable"


def test_does_not_ask_valhalla_for_a_trip_that_it_turns_down(internet):
    internet.will_say(OSRM, None)
    with pytest.raises(TripProblem):
        clients.fetch_road(AUSTIN, SEATTLE)
    assert [server for server, _ in internet.asked] == [OSRM]


def test_all_calls_of_a_trip_share_one_deadline(internet, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(clients, "perf_counter", lambda: now[0])
    left = []

    def slow(method, url, fields, timeout):
        left.append(timeout.total)
        now[0] += 4
        raise urllib3.exceptions.ReadTimeoutError(None, url, "too slow")

    monkeypatch.setattr(clients.http, "request", slow)
    with clients.outside_calls():
        assert clients._get("https://one.test/") is None
        assert clients._get("https://two.test/") is None
        assert clients._get("https://three.test/") is None
    assert left == [8, 4], "the third is not even asked"


def test_never_asks_more_than_the_owners_allow(internet, monkeypatch):
    monkeypatch.setattr(clients, "monotonic", lambda: 90)
    internet.will_say(OSRM, {})
    answers = [clients._get(f"https://{OSRM}/") for _ in range(70)]
    assert answers == [{}] * 60 + [None] * 10
    assert len(internet.asked) == 60


@pytest.mark.parametrize("code", ["NoRoute", "NoSegment"])
def test_no_road_is_an_answer_too(internet, code):
    internet.will_say(OSRM, (400, {"code": code}))
    with pytest.raises(TripProblem) as caught:
        clients.fetch_road(AUSTIN, HOUSTON)
    assert (caught.value.code, caught.value.status) == ("no_road", 422)


def test_too_short_to_plan(internet):
    next_door = (30.268, -97.744)
    line = encode(np.array([AUSTIN, next_door]))
    internet.will_say(OSRM, {"code": "Ok", "routes": [{"geometry": line, "distance": 300.0}]})
    with pytest.raises(TripProblem, match="less than a mile apart"):
        clients.fetch_road(AUSTIN, next_door)
