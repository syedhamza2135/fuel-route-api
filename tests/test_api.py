"""The API from the outside. Every answer is held against what the docs promise."""

import json
from time import sleep
from urllib.parse import parse_qs, urlencode, urlsplit

import jsonschema
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from rest_framework.throttling import ScopedRateThrottle

from planner.geometry import Road, decode
from planner.models import Station
from planner.trip import TripRequest, plan_trip

from .conftest import OSRM, PHOTON, recorded

pytestmark = pytest.mark.django_db

TRIP, GEOJSON, PLACES = "/api/v1/trip", "/api/v1/trip.geojson", "/api/v1/places"
DALLAS_HOUSTON = {"start": "Dallas, TX", "finish": "Houston, TX"}


@pytest.fixture(scope="module")
def promises(django_db_setup, django_db_blocker):
    from django.test import Client

    with django_db_blocker.unblock():
        return Client().get("/api/v1/schema", headers={"accept": "application/json"}).json()


@pytest.fixture
def call(client, promises, internet):
    """Any request to the API. An answer that is not in the docs fails the test."""

    def call(path, query=None, method="get", **options):
        url = f"{path}?{query if isinstance(query, str) else urlencode(query or {})}"
        response = client.generic(method.upper(), url, **options)
        promised = promises["paths"][path].get(method, promises["paths"][path]["get"])
        kinds = promised["responses"][str(response.status_code)]["content"]
        assert response["Content-Type"] in kinds
        answer = response.json()
        schema = kinds[response["Content-Type"]]["schema"]
        jsonschema.validate(answer, schema | {"components": promises["components"]})
        if response.status_code >= 400:
            assert response["Content-Type"] == "application/problem+json"
            assert answer["status"] == response.status_code
            assert answer["detail"].endswith((".", "?")), "every problem is a whole sentence"
            assert "s-maxage" not in response.get("Cache-Control", ""), "a CDN must not keep it"
        assert response["Access-Control-Allow-Origin"] == "*"
        return response, answer

    internet.will_say(PHOTON, {"features": []})
    return call


# --- Answers ----------------------------------------------------------------------------------


def test_answers_with_the_trip(call):
    response, trip = call(TRIP, DALLAS_HOUSTON)
    assert response.status_code == 200
    assert trip["start"] == {
        "name": "Dallas, TX",
        "lat": 32.78306,
        "lng": -96.80667,
        "matched": "town",
    }
    assert trip["distance_miles"] == 240.0
    assert trip["assumptions"] == {
        "range_miles": 500,
        "miles_per_gallon": 10,
        "tank_gallons": 50,
        "start_gallons": 25.0,
        "finish_gallons": 25.0,
        "reserve_miles": 25.0,
        "stop_cost": 10.0,
        "max_miles_off_route": 5.0,
    }
    (stop,) = trip["stops"]
    assert (stop["state"], stop["estimated"]) == ("TX", False)
    for place in (stop, stop["backup"]):
        listed = Station.objects.filter(name=place["name"], city=place["city"], state="TX")
        assert place["price"] in [round(station.price, 3) for station in listed]


@pytest.mark.parametrize("stop_cost", [0, 10])
def test_the_money_adds_up_to_the_cent(call, stop_cost):
    """Anybody with a calculator can check it: gallons times price, and then the sum."""
    ends = {"start": "New York, NY", "finish": "Los Angeles, CA"}
    _, trip = call(TRIP, ends | {"stop_cost": stop_cost})
    assert len(trip["stops"]) >= 7
    for stop in trip["stops"]:
        assert stop["cost"] == round(stop["gallons"] * stop["price"], 2)
    assert trip["total_fuel_cost"] == round(sum(stop["cost"] for stop in trip["stops"]), 2)
    assert trip["total_gallons"] == round(sum(stop["gallons"] for stop in trip["stops"]), 2)
    ignoring = trip["ignoring_prices"]["total_fuel_cost"]
    assert trip["saved"] == round(ignoring - trip["total_fuel_cost"], 2) > 0
    (chosen,) = [option for option in trip["options"] if option["chosen"]]
    assert chosen["total_fuel_cost"] == trip["total_fuel_cost"]
    assert chosen["stops"] == len(trip["stops"])


def test_post_gives_the_same_answer(call):
    body = json.dumps(DALLAS_HOUSTON | {"start_gallons": 20})
    _, posted = call(TRIP, method="post", data=body, content_type="application/json")
    _, got = call(TRIP, DALLAS_HOUSTON | {"start_gallons": 20})
    del posted["timing"], got["timing"]
    assert posted == got


def test_says_how_many_calls_it_made_and_how_long_they_took(call, internet):
    def slowly(fields):
        sleep(0.03)
        return recorded("dallas_houston_osrm")

    internet.will_say(OSRM, slowly)
    query = {"start": "Fort Worth, TX", "finish": "Houston, TX"}
    first, trip = call(TRIP, query)
    second, again = call(TRIP, query)
    (made,) = trip["timing"]["outside_calls"]
    assert made["server"] == OSRM
    assert 30 <= made["ms"] <= trip["timing"]["total_ms"]
    assert f'outside;desc="outside calls: 1";dur={made["ms"]},' in first["Server-Timing"]
    assert again["timing"]["outside_calls"] == []
    assert 'outside;desc="outside calls: 0";dur=0,' in second["Server-Timing"]


def test_the_links_in_the_answer_work(call, client):
    links = call(TRIP, DALLAS_HOUSTON | {"start_gallons": 20, "stops": 1})[1]["map"]
    kinds = {
        "page": "text/html; charset=utf-8",
        "image": "image/svg+xml",
        "geojson": "application/geo+json",
    }
    for name, kind in kinds.items():
        response = client.get(links[name])
        assert (response.status_code, response["Content-Type"]) == (200, kind)
        assert parse_qs(urlsplit(links[name]).query) == {
            "start": ["Dallas, TX"],
            "finish": ["Houston, TX"],
            "start_gallons": ["20.0"],
            "stops": ["1"],
        }


def test_the_line_in_the_answer_follows_the_road(call):
    road = plan_trip(TripRequest(**DALLAS_HOUSTON)).road
    points = decode(call(TRIP, DALLAS_HOUSTON)[1]["route"]["polyline"])
    off, _ = Road.from_points(points, road.length).nearest(road.points, within=1)
    assert off.max() < 0.06, "miles"
    assert len(points) < len(road.points)


def test_geojson(call):
    _, shapes = call(GEOJSON, DALLAS_HOUSTON)
    road, start, finish, stop = shapes["features"]
    assert road["geometry"]["type"] == "LineString"
    assert road["geometry"]["coordinates"][0] == pytest.approx([-96.807, 32.783], abs=0.01)
    assert start["geometry"]["coordinates"] == [-96.80667, 32.78306], "longitude comes first"
    assert finish["properties"]["name"] == "Finish: Houston, TX"
    assert stop["properties"]["marker-symbol"] == "1"


def test_a_cdn_may_keep_answers_for_a_day(call):
    for path in (TRIP, GEOJSON):
        assert "s-maxage=86400" in call(path, DALLAS_HOUSTON)[0]["Cache-Control"]


def test_places(call):
    _, towns = call(PLACES, {"q": "dal"})
    assert towns[0]["name"] == "Dallas, TX"
    assert call(PLACES)[1] == []


# --- Problems ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "status", "code", "field", "words"),
    [
        ({"start": ""}, 400, "check_these_fields", "start", "Add a start."),
        ({"start": "x" * 300}, 400, "check_these_fields", "start", "too long"),
        (
            {"start_gallons": 60},
            400,
            "check_these_fields",
            "start_gallons",
            "Gallons at the start must be a number from 3 to 50.",
        ),
        ({"start_gallons": "nan"}, 400, "check_these_fields", "start_gallons", "from 3 to 50"),
        ({"stop_cost": "a lot"}, 400, "check_these_fields", "stop_cost", "from 0 to 1,000"),
        ({"stops": 2.5}, 400, "check_these_fields", "stops", "a whole number"),
        ({"star": "Dallas"}, 400, "check_these_fields", "star", "Did you mean start?"),
        (
            {"reserve_miles": 100, "start_gallons": 5},
            400,
            "check_these_fields",
            "start_gallons",
            "The reserve is 10 gallons",
        ),
        ({"start": "Springfield"}, 400, "ambiguous_place", "start", "Add the state."),
        ({"finish": "Dalas, TX"}, 400, "place_not_found", "finish", "no Dalas in Texas"),
        ({"finish": "Nowhere Lane 5"}, 400, "place_not_found", "finish", "was not found"),
        ({"finish": "Toronto, ON"}, 400, "outside_the_usa", "finish", "not in the USA"),
        ({"finish": "Anchorage, AK"}, 400, "outside_the_usa", "finish", "lower 48 states"),
        ({"stops": 0}, 422, "too_few_stops", "stops", "at least 1 fuel stop."),
        (
            {"start_gallons": 50, "finish_gallons": 50},
            422,
            "too_much_at_the_finish",
            "finish_gallons",
            "The most it can arrive with is",
        ),
    ],
)
def test_problems_say_what_to_change(call, query, status, code, field, words):
    response, problem = call(TRIP, DALLAS_HOUSTON | query)
    assert (response.status_code, problem["code"], problem["field"]) == (status, code, field)
    assert words in problem["detail"]


def test_all_the_wrong_fields_at_once(call):
    _, problem = call(TRIP, {"start": "Dallas, TX", "stops": "many"})
    assert problem["invalid_fields"] == {
        "finish": "Add a finish.",
        "stops": "Stops must be a whole number from 0 to 50.",
    }


def test_suggestions_can_be_used_as_they_are(call):
    _, problem = call(TRIP, DALLAS_HOUSTON | {"finish": "Springfield"})
    assert "Springfield, MO" in problem["suggestions"]


def test_the_same_name_twice(call):
    _, problem = call(TRIP, "start=Dallas,TX&start=Austin,TX&finish=Houston,TX")
    assert problem["detail"] == "start is there more than once."


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ("", 400),
        ("{", 400),
        ("null", 400),
        ("[]", 400),
        ('"Dallas"', 400),
        ("7", 400),
        ("{}", 400),
        ('{"start": {}, "finish": ["Houston, TX"]}', 400),
        ('{"start": null, "finish": 12}', 400),
        ('{"start": "Dallas, TX", "finish": "Houston, TX", "stops": true}', 400),
        ('{"start": "Dallas, TX", "finish": "Houston, TX", "stops": 1e400}', 400),
        ('{"start": "Dallas, TX", "finish": "Houston, TX", "stop_cost": NaN}', 400),
        ("[" * 100_000, 413),
        ("[" * 9_000, 400),
        ('{"start": "\\ud800", "finish": "Houston, TX"}', 400),
    ],
)
def test_bodies_that_make_no_sense(call, body, status):
    response, _ = call(TRIP, method="post", data=body, content_type="application/json")
    assert response.status_code == status


def test_a_form_instead_of_json(call):
    body = "start=Dallas&finish=Houston"
    kind = "application/x-www-form-urlencoded"
    response, problem = call(TRIP, method="post", data=body, content_type=kind)
    assert response.status_code == 415
    assert "application/json" in problem["detail"]


@pytest.mark.parametrize("path", [TRIP, GEOJSON, PLACES])
def test_methods_that_are_not_there(call, path):
    response, problem = call(path, method="delete")
    assert response.status_code == 405
    assert "Use GET" in problem["detail"]
    assert "GET" in response["Allow"]


@settings(
    max_examples=300, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(st.text(max_size=60), st.text(max_size=20), st.sampled_from([TRIP, GEOJSON]))
def test_whatever_people_type_there_is_an_answer(call, internet, monkeypatch, start, number, path):
    """`call` fails on anything that isn't in the docs, and a crash isn't."""
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"trips": None, "places": None})
    internet.will_say(OSRM, (400, {"code": "NoRoute"}))  # it did type "LA" once
    call(path, {"start": start, "finish": "Houston, TX", "start_gallons": number})
    call(path, DALLAS_HOUSTON | {"start_gallons": number})
    call(PLACES, {"q": start})


@pytest.mark.parametrize(("path", "limit"), [(TRIP, 60), (PLACES, 300)])
def test_too_many_requests(call, path, limit):
    for _ in range(limit):
        assert call(path)[0].status_code != 429
    response, problem = call(path)
    assert (response.status_code, problem["code"]) == (429, "throttled")
    assert 0 < int(response["Retry-After"]) <= 60


def test_says_when_to_come_back_if_the_free_services_are_down(call, internet):
    internet.will_say(OSRM, None)
    internet.will_say("valhalla1.openstreetmap.de", None)
    response, problem = call(TRIP, {"start": "Austin, TX", "finish": "Houston, TX"})
    assert (response.status_code, problem["code"]) == (503, "routing_unavailable")
    assert response["Retry-After"] == "30"


# --- Everything around it ---------------------------------------------------------------------


def test_an_address_that_does_not_exist(client):
    response = client.get("/api/v1/tripp")
    assert response["Content-Type"] == "application/problem+json"
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert "/api/docs" in response.json()["detail"]


def test_a_bug_still_answers_in_json(client, monkeypatch):
    def broken(request):
        raise ZeroDivisionError

    monkeypatch.setattr("planner.api.views.plan_trip", broken)
    client.raise_request_exception = False
    response = client.get(TRIP, DALLAS_HOUSTON)
    assert response["Content-Type"] == "application/problem+json"
    assert (response.status_code, response.json()["code"]) == (500, "server_error")


def test_other_sites_may_ask_first(client):
    """A browser sends this before a page on another site may POST JSON."""
    asking = {"access-control-request-method": "POST", "origin": "https://example.com"}
    response = client.options(TRIP, headers=asking)
    assert response.status_code == 204
    assert response["Access-Control-Allow-Headers"] == "Content-Type"
    assert "POST" in response["Access-Control-Allow-Methods"]


def test_health(client, monkeypatch):
    assert client.get("/healthz").json() == {"ok": True, "stations": 6626}


def test_health_without_any_prices(client):
    from planner.models import Station
    from planner.stations import price_list

    Station.objects.all().delete()  # undone when the test is over
    price_list.cache_clear()
    response = client.get("/healthz")
    assert (response.status_code, response.json()["code"]) == (503, "no_prices")
    assert "load_data" in response.json()["detail"]
