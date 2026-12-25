import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from planner.geometry import Road, decode, encode, miles_between, simplify

coordinates = st.tuples(st.integers(-8_999_999, 8_999_999), st.integers(-17_999_999, 17_999_999))


def test_reads_the_example_in_googles_documentation():
    assert decode("_p~iF~ps|U_ulLnnqC_mqNvxq`@").tolist() == [
        [38.5, -120.2],
        [40.7, -120.95],
        [43.252, -126.453],
    ]


@given(st.lists(coordinates, min_size=1, max_size=40))
def test_any_line_comes_back_the_same(whole):
    points = np.array(whole) / 1e5
    assert decode(encode(points)) == pytest.approx(points)


@pytest.fixture(scope="module")
def winding_road():
    """A made-up road of about 400 miles that never goes straight for long."""
    random = np.random.default_rng(7)
    heading = random.normal(0, 0.15, 8000).cumsum() * 0.3
    steps = np.column_stack((np.sin(heading), np.cos(heading))) * 0.0009
    return np.array([39.0, -98.0]) + steps.cumsum(axis=0)


def test_simplifying_moves_the_road_less_than_it_promises(winding_road):
    keep = simplify(winding_road, tolerance=0.02)
    assert len(keep) < len(winding_road) / 4
    assert (keep[0], keep[-1]) == (0, len(winding_road) - 1)
    distance, _ = Road.from_points(winding_road[keep], 400).nearest(winding_road, within=1)
    assert distance.max() < 0.02


def test_nearest_agrees_with_checking_every_point(winding_road):
    road = Road.from_points(winding_road, 400)
    spots = winding_road[::400] + np.random.default_rng(3).normal(0, 0.05, (20, 2))
    distance, mile = road.nearest(spots, within=5)
    for spot, found, at in zip(spots, distance, mile, strict=True):
        every = [miles_between(spot, point) for point in road.points]
        if found == np.inf:
            assert min(every) > 5
        else:
            assert found == pytest.approx(min(every), abs=0.05)
            assert miles_between(spot, road.at([at])[0]) == pytest.approx(found, abs=0.01)


def test_mile_marks_add_up_to_the_length_the_router_gave(winding_road):
    road = Road.from_points(winding_road, 412.5)
    assert road.length == pytest.approx(412.5)
    assert road.simplified(0.02).length == pytest.approx(412.5)
