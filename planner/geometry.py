"""A road as numbers: where it goes, and how many miles in each point is.

Nothing here knows about Django, fuel or the internet. Points are always (latitude, longitude).
"""

from dataclasses import dataclass, replace
from typing import Self

import numpy as np

MILES_PER_DEGREE = np.radians(1) * 3958.8  # going north. Going east it shrinks with latitude.


def miles_between(a, b) -> float:
    """In a straight line, close enough for anything inside one country."""
    north = (b[0] - a[0]) * MILES_PER_DEGREE
    east = (b[1] - a[1]) * MILES_PER_DEGREE * np.cos(np.radians((a[0] + b[0]) / 2))
    return float(np.hypot(north, east))


def decode(text: str, precision: int = 5) -> np.ndarray:
    """Read a polyline, the compact text that routing services use for a line on a map.

    Each number is a run of characters with 5 bits in each. A sixth bit means "more to come".
    Numbers alternate between latitude and longitude, and each is a step from the last point.
    """
    codes = np.frombuffer(text.encode(), np.uint8).astype(np.int64) - 63
    ends = np.flatnonzero(codes < 32)
    starts = np.concatenate(([0], ends[:-1] + 1))
    place = np.arange(len(codes)) - np.repeat(starts, ends - starts + 1)
    numbers = np.add.reduceat((codes & 31) << (5 * place), starts)
    steps = np.where(numbers & 1, ~(numbers >> 1), numbers >> 1)  # the lowest bit is the sign
    return steps.reshape(-1, 2).cumsum(axis=0) / 10**precision


def encode(points: np.ndarray, precision: int = 5) -> str:
    """The reverse of decode."""
    whole = np.round(points * 10**precision).astype(np.int64)
    steps = np.diff(whole, axis=0, prepend=[[0, 0]]).ravel()
    numbers = np.where(steps < 0, ~(steps << 1), steps << 1)[:, None]
    shifts = 5 * np.arange(6)  # six groups of five bits hold the longest step on Earth
    more = numbers >> (shifts + 5) > 0
    codes = (numbers >> shifts & 31) + 32 * more + 63
    used = np.column_stack((np.ones(len(numbers), bool), more[:, :-1]))
    return codes[used].astype(np.uint8).tobytes().decode()


def simplify(points: np.ndarray, tolerance: float, passes: int = 6) -> np.ndarray:
    """Row numbers of the points to keep. The line moves by less than `tolerance` miles.

    Each pass looks at every second point and drops it if the straight line past it is close
    enough. Every pass can move the line a little, so the passes share out the tolerance, and
    later ones get more of it because they join longer stretches.
    """
    share = 1.6 ** np.arange(passes)
    share *= tolerance / share.sum()
    keep = np.arange(len(points))
    y = points[:, 0] * MILES_PER_DEGREE
    x = points[:, 1] * MILES_PER_DEGREE * np.cos(np.radians(points[:, 0].mean()))
    for number, allowed in enumerate(share):
        i = 1 + number % 2  # look at b, between its neighbours a and c
        a, b, c = slice(i - 1, -2, 2), slice(i, -1, 2), slice(i + 1, None, 2)
        dx, dy = x[c] - x[a], y[c] - y[a]
        ex, ey = x[b] - x[a], y[b] - y[a]
        along = ex * dx + ey * dy
        straight = np.abs(dx * ey - dy * ex) <= allowed * np.hypot(dx, dy)
        straight &= (along >= 0) & (along <= dx * dx + dy * dy)
        left = np.ones(len(keep), bool)
        left[b] = ~straight
        keep, x, y = keep[left], x[left], y[left]
    return keep


@dataclass(frozen=True)
class Road:
    """A route from start to finish."""

    points: np.ndarray  # (n, 2)
    miles: np.ndarray  # (n,) from the start
    stored: str | None = None  # the day, for an old answer that stands in for a new one

    @classmethod
    def from_points(cls, points: np.ndarray, length: float) -> Self:
        """`length` is the routing service's own figure, so the mile marks agree with it."""
        middle = np.radians((points[1:, 0] + points[:-1, 0]) / 2)
        north, east = np.diff(points, axis=0).T * MILES_PER_DEGREE
        miles = np.concatenate(([0.0], np.hypot(north, east * np.cos(middle)).cumsum()))
        return cls(points, miles * (length / miles[-1]) if miles[-1] else miles)

    @property
    def length(self) -> float:
        return float(self.miles[-1])

    def simplified(self, tolerance: float) -> Self:
        """The same road with far fewer points. Those that stay keep their exact mile."""
        keep = simplify(self.points, tolerance)
        return replace(self, points=self.points[keep], miles=self.miles[keep])

    def at(self, miles) -> np.ndarray:
        """Where the truck is after this many miles."""
        lat, lng = self.points.T
        return np.column_stack(
            (np.interp(miles, self.miles, lat), np.interp(miles, self.miles, lng))
        )

    def nearest(self, places: np.ndarray, within: float, piece: int = 150):
        """How far each place is from the road, and the mile where the road passes it.

        Places farther than `within` miles get a distance of infinity. The road is taken a piece
        at a time, and each piece only looks at the places in its own box on the map.
        """
        lat, lng = places.T
        distance = np.full(len(places), np.inf)
        mile = np.zeros(len(places))
        for i in range(0, len(self.points) - 1, piece):
            part = self.points[i : i + piece + 1]
            (south, west), (north, east) = part.min(axis=0), part.max(axis=0)
            scale = MILES_PER_DEGREE * np.cos(np.radians((south + north) / 2))
            up, side = within / MILES_PER_DEGREE, 1.02 * within / scale
            near = np.flatnonzero(
                (lat > south - up) & (lat < north + up) & (lng > west - side) & (lng < east + side)
            )
            if not len(near):
                continue
            y, x = part[:, 0] * MILES_PER_DEGREE, part[:, 1] * scale
            dx, dy = np.diff(x), np.diff(y)
            ex = lng[near, None] * scale - x[:-1]
            ey = lat[near, None] * MILES_PER_DEGREE - y[:-1]
            share = (ex * dx + ey * dy) / np.maximum(dx * dx + dy * dy, 1e-12)
            share = np.minimum(np.maximum(share, 0), 1)
            ex -= share * dx
            ey -= share * dy
            squared = ex * ex + ey * ey

            row, best = np.arange(len(near)), squared.argmin(axis=1)
            off, share = np.sqrt(squared[row, best]), share[row, best]
            closer = (off <= within) & (off < distance[near])
            near, best = near[closer], best[closer] + i
            distance[near] = off[closer]
            step = self.miles[best + 1] - self.miles[best]
            mile[near] = self.miles[best] + share[closer] * step
        return distance, mile
