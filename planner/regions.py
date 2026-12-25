"""Which state a point is in, from a small picture of the country.

One pixel covers about a square mile and its colour is the state, so asking is one look at an
array, however many points there are. scripts/build_regions.py draws the picture.
"""

from functools import cache
from itertools import groupby, pairwise

import numpy as np
from django.conf import settings

from .geometry import Road

SOUTH, WEST, CELL = 24.0, -125.0, 0.02  # degrees
SHAPE = (1300, 2950)  # up to 50 north and 66 west


@cache
def _picture():
    with np.load(settings.DATA_DIR / "regions.npz") as file:
        return file["grid"], file["names"].tolist()


def region_at(points) -> list[str]:
    """ "TX", "Canada", "Mexico", or "" for anywhere else, for each point."""
    grid, names = _picture()
    row, column = np.floor((np.asarray(points) - [SOUTH, WEST]) / CELL).astype(int).T
    inside = (row >= 0) & (row < SHAPE[0]) & (column >= 0) & (column < SHAPE[1])
    found = np.zeros(len(row), int)
    found[inside] = grid[row[inside], column[inside]]
    return [names[i] for i in found]


def in_the_lower_48(lat: float, lng: float) -> bool:
    """For a point that somebody typed. Close to the shore or the border counts as inside."""
    region = region_at([(lat, lng)])[0]
    return len(region) == 2 or bool(_touches_a_state([(lat, lng)], reach=1 if region else 3)[0])


def points_abroad(road: Road) -> np.ndarray:
    """Where this road is in Canada or Mexico, one point for every mile of it.

    A road along a river border can be a pixel off, so next door to a state doesn't count.
    """
    points = road.at(np.arange(0.5, road.length))
    foreign = [region in ("Canada", "Mexico") for region in region_at(points)]
    points = points[np.array(foreign, dtype=bool)]
    return points[~_touches_a_state(points, reach=1)]


def _touches_a_state(points, reach: int) -> np.ndarray:
    """Whether any pixel within `reach` steps of each point is in a state."""
    points = np.asarray(points, dtype=float).reshape(-1, 2)
    found = np.zeros(len(points), dtype=bool)
    for north in range(-reach, reach + 1):
        for east in range(-reach, reach + 1):
            regions = region_at(points + np.array([north, east]) * CELL)
            found |= np.array([len(region) == 2 for region in regions], dtype=bool)
    return found


def states_along(road: Road, shortest: float = 3) -> list[tuple[str, float, float]]:
    """(state, from mile, to mile) for each state in turn.

    Roads that follow a river border seem to hop back and forth, so visits shorter than
    `shortest` miles are left out.
    """
    visits: list[tuple[str, float, float]] = []
    mile = 0.0
    for state, group in groupby(region_at(road.at(np.arange(0, road.length, 0.5)))):
        length = len(list(group)) * 0.5
        if len(state) == 2 and length >= min(shortest, road.length / 4):
            if visits and visits[-1][0] == state:
                visits[-1] = (state, visits[-1][1], mile + length)
            else:
                visits.append((state, mile, mile + length))
        mile += length
    # Close the gaps that the short visits left.
    edges = [0.0, *((a[2] + b[1]) / 2 for a, b in pairwise(visits)), road.length]
    return [
        (state, begin, end)
        for (state, *_), (begin, end) in zip(visits, pairwise(edges), strict=False)
    ]
