import json
import logging
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

import requests
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase

from planner.matching import all_stations

FIXTURES = Path(__file__).parent / "fixtures"
RECORDED = {  # by the longitude the route starts at
    "-96.80667": json.loads((FIXTURES / "dallas_houston_osrm.json").read_text()),
    "-87.65005": json.loads((FIXTURES / "chicago_denver_osrm.json").read_text()),
    "-122.41942": json.loads((FIXTURES / "san_francisco_los_angeles_osrm.json").read_text()),
}
TRIP = {"start": "Dallas, TX", "finish": "Houston, TX"}


def answer(data, status=200):
    return Mock(status_code=status, json=Mock(return_value=data))


def recorded_answer(url, **kwargs):
    start = url.split("/driving/")[1].split(",")[0]
    return answer(RECORDED[start])


class TripApiTests(TestCase):
    """The real price list, and OSRM answers recorded in December 2026."""

    @classmethod
    def setUpTestData(cls):
        call_command("load_stations", stdout=StringIO())

    def setUp(self):
        logging.disable(logging.WARNING)
        self.addCleanup(logging.disable, logging.NOTSET)
        cache.clear()
        all_stations.cache_clear()
        self.addCleanup(all_stations.cache_clear)
        patcher = patch("planner.external.session.get", side_effect=recorded_answer)
        self.internet = patcher.start()
        self.addCleanup(patcher.stop)

    def get(self, **params):
        return self.client.get("/api/trip/", params)

    def test_plan_for_dallas_to_houston(self):
        response = self.get(**TRIP)
        self.assertEqual(response.status_code, 200)
        trip = response.json()
        self.assertEqual(trip["distance_miles"], 240.0)
        self.assertEqual(trip["total_gallons"], 24.0)  # 10 miles per gallon
        self.assertEqual(len(trip["fuel_stops"]), 1)
        stop = trip["fuel_stops"][0]
        self.assertAlmostEqual(stop["price_per_gallon"] * 24, trip["total_fuel_cost"], delta=0.05)
        self.assertLess(stop["price_per_gallon"], trip["average_price_on_route"])

    def test_a_long_trip_never_runs_out_of_its_500_miles(self):
        trip = self.get(start="Chicago, IL", finish="Denver, CO").json()
        self.assertEqual((trip["distance_miles"], trip["total_gallons"]), (1004.8, 100.5))
        self.assertGreaterEqual(len(trip["fuel_stops"]), 2)
        fuel, here = 50, 0
        for stop in trip["fuel_stops"]:
            fuel -= stop["mile"] - here
            here = stop["mile"]
            self.assertGreaterEqual(fuel, 10)
            fuel += round(stop["gallons"] * 10)
            self.assertLessEqual(fuel, 500)
        self.assertGreaterEqual(fuel - (1005 - here), 50)
        paid = sum(stop["cost"] for stop in trip["fuel_stops"])
        self.assertAlmostEqual(paid, trip["total_fuel_cost"], places=2)

    def test_a_route_the_price_list_does_not_cover(self):
        trip = self.get(start="San Francisco", finish="Los Angeles").json()
        self.assertEqual([stop["listed"] for stop in trip["fuel_stops"]], [False])
        self.assertAlmostEqual(trip["total_fuel_cost"], 38.1 * 4.803, delta=0.05)
        self.assertIn("1 stop is an estimate", trip["note"])

    def test_one_outside_call_then_none(self):
        first, second = self.get(**TRIP).json(), self.get(**TRIP).json()
        self.assertEqual(first["timing"]["outside_api_calls"], 1)
        self.assertEqual(second["timing"]["outside_api_calls"], 0)
        self.assertEqual(self.internet.call_count, 1)

    def test_post_gives_the_same_plan_with_or_without_the_last_slash(self):
        by_get = self.get(**TRIP).json()
        for url in ("/api/trip/", "/api/trip"):
            by_post = self.client.post(url, TRIP, content_type="application/json").json()
            self.assertEqual(by_get["fuel_stops"], by_post["fuel_stops"])

    def test_full_tank_covers_a_short_trip(self):
        trip = self.get(**TRIP, start_full="true").json()
        self.assertEqual((trip["fuel_stops"], trip["total_fuel_cost"]), ([], 0))

    def test_map_url_opens_the_same_trip_without_a_new_call(self):
        url = urlparse(self.get(**TRIP).json()["map_url"])
        self.assertEqual(parse_qs(url.query)["start"], ["Dallas, TX"])
        page = self.client.get(f"{url.path}?{url.query}")
        self.assertContains(page, "24.0 gallons for 240.0 miles")
        self.assertEqual(self.internet.call_count, 1)
        # Django's default hides the address, and then OpenStreetMap refuses to send tiles.
        self.assertEqual(page["Referrer-Policy"], "strict-origin-when-cross-origin")

    def test_problems_with_the_request_come_back_as_a_400(self):
        response = self.get(start="Dallas, TX")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["fields"], {"finish": ["This field is required."]})

        response = self.get(start="Springfield", finish="Dallas, TX")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Add the state", response.json()["error"])

        response = self.client.post("/api/trip/", "{oops", content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("JSON parse error", response.json()["error"])

    def test_uses_the_second_server_if_the_first_is_down(self):
        self.internet.side_effect = [requests.ConnectionError(), answer(RECORDED["-96.80667"])]
        response = self.get(**TRIP)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["timing"]["outside_api_calls"], 2)

    def test_both_servers_down(self):
        self.internet.side_effect = requests.ConnectionError()
        response = self.get(**TRIP)
        self.assertEqual(response.status_code, 502)
        self.assertIn("did not answer", response.json()["error"])

    def test_no_road_between_them(self):
        self.internet.side_effect = [answer({"code": "NoRoute"}, status=400)]
        response = self.get(start="Dallas, TX", finish="Honolulu, HI")
        self.assertEqual(response.status_code, 422)
        self.assertIn("no driving route", response.json()["error"])

    def test_an_address_the_lookup_service_can_not_read(self):
        self.internet.side_effect = [answer({"error": "Bad request"}, status=400)]
        response = self.get(start="1 Nowhere Street, Dallas", finish="Houston, TX")
        self.assertEqual(response.status_code, 400)
        self.assertIn("was not found in the USA", response.json()["error"])
