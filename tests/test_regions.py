from itertools import pairwise

import numpy as np
import pytest

from planner.geometry import Road
from planner.regions import in_the_lower_48, miles_outside, region_at, states_along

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


def test_a_beach_town_still_counts():
    assert region_at([(24.5551, -81.7800)])[0] in ("FL", "")
    assert in_the_lower_48(24.5551, -81.7800)  # Key West


def test_states_are_in_order_and_leave_no_gaps():
    dallas, oklahoma_city, kansas_city = (32.78, -96.80), (35.47, -97.52), (39.10, -94.58)
    road = Road.from_points(np.array([dallas, oklahoma_city, kansas_city]), 560)
    states = states_along(road)
    assert [code for code, *_ in states][:3] == ["TX", "OK", "KS"]
    assert states[0][1] == 0
    assert states[-1][2] == pytest.approx(560)
    for (_, _, end), (_, start, _) in pairwise(states):
        assert end == start


def test_counts_the_miles_in_canada():
    detroit, buffalo = (42.33, -83.05), (42.89, -78.88)
    straight = Road.from_points(np.array([detroit, buffalo]), 215)
    assert miles_outside(straight) > 100
