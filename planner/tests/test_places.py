from unittest.mock import patch

from django.test import SimpleTestCase

from planner.errors import TripError
from planner.places import find_place


class FindPlaceTests(SimpleTestCase):
    def test_different_ways_to_write_the_same_town(self):
        for text in ("St. Louis, MO", "saint louis, mo", "St Louis MO", "St. Louis, Missouri, USA"):
            with self.subTest(text):
                place, calls = find_place(text)
                self.assertEqual(place.name, "St. Louis, MO")
                self.assertEqual(calls, 0)

    def test_other_ways_to_write_the_state(self):
        self.assertEqual(find_place("Raleigh, North Carolina")[0].name, "Raleigh, NC")
        self.assertEqual(find_place("Washington, D.C.")[0].name, "Washington, DC")

    def test_big_cities_do_not_need_a_state(self):
        for text, name in (
            ("New York", "New York, NY"),
            ("los angeles", "Los Angeles, CA"),
            ("Chicago", "Chicago, IL"),
            ("Portland", "Portland, OR"),
        ):
            with self.subTest(text):
                self.assertEqual(find_place(text)[0].name, name)

    def test_coordinates(self):
        place, calls = find_place("32.7767, -96.7970")
        self.assertEqual((place.lat, place.lng, calls), (32.7767, -96.797, 0))

    def test_coordinates_outside_the_usa(self):
        with self.assertRaisesMessage(TripError, "not in the USA"):
            find_place("51.5074, -0.1278")

    def test_a_state_is_not_a_town(self):
        with self.assertRaisesMessage(TripError, '"Ohio" is a state'):
            find_place("Ohio")

    def test_a_name_many_towns_share_needs_a_state(self):
        for text in ("Springfield", "Kansas City", "Columbus"):
            with self.subTest(text), self.assertRaisesMessage(TripError, f"{text}, "):
                find_place(text)

    @patch("planner.external.geocode", return_value=(("White House", 38.8976, -77.0366), 1))
    def test_street_address_is_looked_up_online(self, geocode):
        place, calls = find_place("1600 Pennsylvania Ave NW, Washington, DC")
        self.assertEqual((place.name, calls), ("White House", 1))

    @patch("planner.external.geocode", return_value=(None, 1))
    def test_unknown_place(self, geocode):
        with self.assertRaisesMessage(TripError, "was not found in the USA"):
            find_place("Toronto, ON")
