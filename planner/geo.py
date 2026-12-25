"""Small geometry helpers. Points are always (lat, lng) rows in degrees."""

import numpy as np

EARTH_RADIUS_MILES = 3958.8


def unit_vectors(points):
    """Points on a globe of radius 1. The angle between two of them is their distance."""
    lat, lng = np.radians(points[:, 0]), np.radians(points[:, 1])
    return np.column_stack((np.cos(lat) * np.cos(lng), np.cos(lat) * np.sin(lng), np.sin(lat)))


def closest(points, targets):
    """For every point, the row number of its closest target and the miles to it."""
    # The larger the cosine of the angle between two points, the closer they are.
    cosines = unit_vectors(points) @ unit_vectors(targets).T
    row = cosines.argmax(axis=1)
    best = cosines[np.arange(len(points)), row]
    return row, EARTH_RADIUS_MILES * np.arccos(np.clip(best, -1, 1))


def decode_polyline(text):
    """Decode Google's polyline format, which is how OSRM sends a route.

    Each number is a run of characters holding 5 bits each. A character of 32 or more
    means "more to come". Numbers alternate lat, lng and are steps from the last point.
    """
    chars = np.frombuffer(text.encode(), dtype=np.uint8).astype(np.int64) - 63
    ends = np.flatnonzero(chars < 32)
    starts = np.concatenate(([0], ends[:-1] + 1))
    position = np.arange(len(chars)) - np.repeat(starts, ends - starts + 1)
    numbers = np.add.reduceat((chars & 31) << (5 * position), starts)
    steps = (numbers >> 1) ^ -(numbers & 1)  # the lowest bit is the sign
    return steps.reshape(-1, 2).cumsum(axis=0) / 1e5


def mile_markers(points, total_miles):
    """One (lat, lng) for every whole mile of the route, from 0 to the end."""
    vectors = unit_vectors(points)
    legs = np.linalg.norm(np.diff(vectors, axis=0), axis=1)
    travelled = np.concatenate(([0], legs.cumsum()))
    travelled *= total_miles / travelled[-1]
    miles = np.arange(int(total_miles) + 1)
    return np.column_stack(
        (np.interp(miles, travelled, points[:, 0]), np.interp(miles, travelled, points[:, 1]))
    )
