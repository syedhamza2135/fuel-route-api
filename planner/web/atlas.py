"""A map drawn by this server: state lines, the road and the stops, as one SVG.

It is the picture behind `map.image` in the API, and what the page shows until the interactive
map has loaded. It needs no map tiles, so it can't be slow or down.
"""

import json
from functools import cache

import numpy as np
from django.conf import settings

from ..geometry import simplify

SCALE = 100  # drawing units per degree of longitude
TOP, LEFT = 50.0, -125.0
SMALL = {"CT", "DE", "MA", "MD", "NH", "NJ", "RI", "VT"}  # too close together on a wide map


def project(points) -> np.ndarray:
    """(latitude, longitude) to (x, y). Web Mercator, so that it lines up with the web map."""
    lat, lng = np.asarray(points, dtype=float).T
    return np.column_stack((lng - LEFT, _north(TOP) - _north(lat))) * SCALE


def _north(lat):
    return np.degrees(np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)))


def side(here, there) -> str:
    """Which way a name should lean, so that it stays on the map and off the road."""
    up_or_down = "south" if here[1] > there[1] else "north"
    return f"{up_or_down} {'east' if here[0] > there[0] else 'west'}"


def corners(view) -> list[list[float]]:
    """The reverse, for the web map: south-west and north-east as (longitude, latitude)."""
    left, top, width, height = view

    def place(x, y):
        north = np.radians(_north(TOP) - y / SCALE)
        lat = np.degrees(2 * np.arctan(np.exp(north)) - np.pi / 2)
        return [round(x / SCALE + LEFT, 4), round(float(lat), 4)]

    return [place(left, top + height), place(left + width, top)]


@cache
def _outline() -> dict:
    return json.loads((settings.DATA_DIR / "outline.json").read_text())


def drawing(trip=None, ratio: float = 1.6, caption: int = 0) -> dict:
    """Everything planner/map.svg needs: the country, and the trip if there is one.

    `caption` leaves that much room under the map. The map is 1,000 wide.
    """
    outline = _outline()
    if trip is None:
        view, route, spots, ends = (-150, 0, 6150, 3500), "", [], []
    else:
        line = project(trip.road.points)
        view = _frame(line.min(axis=0), line.max(axis=0), ratio)
        keep = simplify(trip.road.points, tolerance=view[2] / SCALE * 0.1)
        route = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in line[keep])
        spots = [
            (stop, *project([(stop.pump.station.lat, stop.pump.station.lng)])[0])
            for stop in trip.stops
        ]
        ends = [
            {"name": spot.name, "x": round(x, 1), "y": round(y, 1), "side": side(here, there)}
            for spot, here, there in (
                (trip.start, line[0], line[-1]),
                (trip.finish, line[-1], line[0]),
            )
            for x, y in [here]
        ]
    left, top, width, height = view
    unit = width / 1000
    unnamed = {"DC"} | (SMALL if width > 2500 else set())
    return {
        "view": f"{left:.1f} {top:.1f} {width:.1f} {height + caption * unit:.1f}",
        "corners": corners(view),
        "land": outline["land"],
        "borders": outline["borders"],
        "labels": [
            (code, x, y)
            for code, (x, y) in outline["labels"].items()
            if left < x < left + width and top < y < top + height and code not in unnamed
        ],
        "route": route,
        "ends": ends,
        "stops": [
            (stop.number, round(x, 1), round(y, 1), round(stop.pump.mile / trip.road.length, 2))
            for stop, x, y in spots
        ],
        "unit": round(unit, 3),
        "foot": round(top + height, 1),
        "left": round(left, 1),
    }


def _frame(low, high, ratio):
    """A box around the route with some room to breathe, never closer than about 150 miles."""
    width, height = np.maximum((high - low) * 1.16, 150)
    width, height = max(width, height * ratio), max(height, width / ratio)
    x, y = (low + high) / 2 - (width / 2, height / 2)
    return float(x), float(y), float(width), float(height)
