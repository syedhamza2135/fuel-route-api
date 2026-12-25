import json
from io import StringIO

import pytest
from django.core.management import call_command

pytestmark = pytest.mark.django_db

DALLAS_HOUSTON = {"start": "Dallas, TX", "finish": "Houston, TX"}


@pytest.fixture
def ask(client, internet):
    internet.has_roads("dallas_houston")
    return lambda **query: client.get("/api/v1/trip", DALLAS_HOUSTON | query)


def test_answers_with_the_trip(ask):
    response = ask()
    trip = response.json()
    assert response.status_code == 200
    assert trip["start"]["name"] == "Dallas, TX"
    assert trip["distance_miles"] == 240.0
    assert trip["total_gallons"] == pytest.approx(24, abs=1)
    assert trip["total_fuel_cost"] == sum(stop["cost"] for stop in trip["stops"])
    assert trip["saved"] > 0
    assert trip["assumptions"] | {"range_miles": 500, "miles_per_gallon": 10} == trip["assumptions"]
    (stop,) = trip["stops"]
    assert stop["cost"] == pytest.approx(stop["gallons"] * stop["price"], abs=0.02)
    assert stop["state"] == "TX"
    assert stop["why"]


def test_one_outside_call_and_none_the_second_time(ask):
    first, second = ask().json(), ask().json()
    assert [call["server"] for call in first["timing"]["outside_calls"]] == [
        "router.project-osrm.org"
    ]
    assert second["timing"]["outside_calls"] == []
    assert second["stops"] == first["stops"]


def test_post_gives_the_same_answer(ask, client):
    posted = client.post("/api/v1/trip", DALLAS_HOUSTON, content_type="application/json")
    assert posted.json()["stops"] == ask().json()["stops"]


def test_the_links_in_the_answer_work(ask, client):
    links = ask(start_gallons=20).json()["map"]
    page, image = client.get(links["page"]), client.get(links["image"])
    assert (page.status_code, page["Content-Type"]) == (200, "text/html; charset=utf-8")
    assert (image.status_code, image["Content-Type"]) == (200, "image/svg+xml")


def test_a_cdn_may_keep_answers_but_not_errors(ask):
    assert "s-maxage=86400" in ask()["Cache-Control"]
    assert "s-maxage" not in ask(start="Springfield").get("Cache-Control", "")


@pytest.mark.parametrize(
    ("query", "status", "code"),
    [
        ({"start": ""}, 400, "check_these_fields"),
        ({"start_gallons": 60}, 400, "check_these_fields"),
        ({"stop_cost": "a lot"}, 400, "check_these_fields"),
        ({"start": "Springfield"}, 400, "ambiguous_place"),
        ({"finish": "Dalas, TX"}, 400, "place_not_found"),
        ({"finish": "Toronto, ON", "_photon": []}, 400, "place_not_found"),
        ({"finish": "43.65,-79.38"}, 400, "outside_the_usa"),
        ({"finish": "Anchorage, AK"}, 400, "outside_the_usa"),
        ({"max_stops": 0}, 422, "too_few_stops"),
    ],
)
def test_problems_say_what_is_wrong(ask, internet, query, status, code):
    internet.will_say("photon.komoot.io", {"features": query.pop("_photon", [])})
    response = ask(**query)
    problem = response.json()
    assert response.status_code == problem["status"] == status
    assert response["Content-Type"] == "application/problem+json"
    assert problem["code"] == code
    assert problem["detail"]


def test_a_problem_with_a_place_says_which_one_and_what_to_try(ask):
    problem = ask(finish="Springfield").json()
    assert problem["field"] == "finish"
    assert "Springfield, MO" in problem["suggestions"]


def test_too_many_requests(ask):
    answers = [ask().status_code for _ in range(60)]
    assert set(answers) == {200}
    refused = ask()
    assert refused.status_code == 429
    assert refused.json()["code"] == "throttled"
    assert int(refused["Retry-After"]) <= 60


def test_places(client):
    found = client.get("/api/v1/places", {"q": "dal"}).json()
    assert found[0]["name"] == "Dallas, TX"
    assert client.get("/api/v1/places").json() == []


def test_the_documentation_matches_the_code(client):
    schema = StringIO()
    call_command(
        "spectacular", validate=True, fail_on_warn=True, format="openapi-json", stdout=schema
    )
    paths = json.loads(schema.getvalue())["paths"]
    assert set(paths) == {"/api/v1/trip", "/api/v1/places", "/api/v1/driver"}
    assert client.get("/api/docs").status_code == 200


def test_health(client):
    assert client.get("/healthz").json() == {"ok": True, "stations": 6626}
