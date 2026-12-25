from itertools import pairwise

import numpy as np
import pytest

from planner import regions
from planner.geometry import Road
from planner.regions import in_the_lower_48, points_abroad, region_at, states_along

PLACES = {
    "Detroit": (42.33, -83.05, "MI"),
    "Windsor, across the river": (42.29, -83.02, "Canada"),
    "Buffalo": (42.89, -78.88, "NY"),
    "El Paso": (31.80, -106.45, "TX"),
    "Ciudad Juarez, across the river": (31.66, -106.42, "Mexico"),
    "San Diego": (32.75, -117.13, "CA"),
    "Tijuana": (32.45, -117.00, "Mexico"),
    "Four Corners, two miles inside New Mexico": (36.98, -109.02, "NM"),
    "the Atlantic": (35.0, -70.0, ""),
    "Honolulu": (21.3, -157.86, ""),
}


@pytest.mark.parametrize("name", PLACES)
def test_knows_which_side_of_the_border_it_is_on(name):
    lat, lng, region = PLACES[name]
    assert region_at([(lat, lng)]) == [region]
    assert in_the_lower_48(lat, lng) == (len(region) == 2)


@pytest.mark.parametrize(
    ("lat", "lng"),
    [(24.5551, -81.7800), (49.0, -122.265), (48.6011, -93.4108), (45.1889, -67.2786)],
    ids=["Key West", "Sumas, WA", "International Falls, MN", "Calais, ME"],
)
def test_towns_on_the_shore_and_the_border_count(lat, lng):
    assert in_the_lower_48(lat, lng)


def test_states_are_in_order_and_leave_no_gaps():
    dallas, oklahoma_city, kansas_city = (32.78, -96.80), (35.47, -97.52), (39.10, -94.58)
    road = Road.from_points(np.array([dallas, oklahoma_city, kansas_city]), 560)
    states = states_along(road)
    assert [code for code, *_ in states][:3] == ["TX", "OK", "KS"]
    assert states[0][1] == 0
    assert states[-1][2] == pytest.approx(560)
    for (_, _, end), (_, start, _) in pairwise(states):
        assert end == start


def test_a_hop_over_a_river_goes_to_the_states_on_both_sides(monkeypatch):
    visits = ["KS"] * 100 + ["MO"] * 4 + ["NE"] * 96  # one for every half a mile
    monkeypatch.setattr(regions, "region_at", lambda points: visits)
    road = Road.from_points(np.array([(39.0, -95.0), (40.0, -95.0)]), 100)
    assert states_along(road) == [("KS", 0, 51), ("NE", 51, 100)]


@pytest.mark.parametrize(
    ("start", "finish", "miles", "country"),
    [
        ((42.33, -83.05), (42.89, -78.88), 215, "Canada"),  # Detroit to Buffalo
        ((32.72, -117.16), (31.34, -110.94), 380, "Mexico"),  # San Diego to Nogales, AZ
    ],
)
def test_finds_the_part_abroad(start, finish, miles, country):
    abroad = points_abroad(Road.from_points(np.array([start, finish]), miles))
    assert 100 < len(abroad) < miles
    assert all(region_at([point]) == [country] for point in abroad)


def test_a_road_along_a_border_river_does_not_count_as_abroad():
    """US 11 follows the St. Lawrence, and the picture is only exact to a mile."""
    along_the_rio_grande = np.array([(27.55, -99.49), (26.92, -99.27), (26.38, -98.86)])
    assert len(points_abroad(Road.from_points(along_the_rio_grande, 90))) < 45
