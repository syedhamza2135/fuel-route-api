"""A map drawn by this server: state lines, the road, and where the stops go on it.

It is the picture behind `map.image` in the API, and what the page shows until the interactive
map has loaded. It needs no map tiles, so it can't be slow or down.
"""

import json
from functools import cache
from typing import NamedTuple

import numpy as np
from django.conf import settings

from ..geometry import simplify

SCALE = 100  # drawing units per degree of longitude
TOP, LEFT = 50.0, -125.0
SMALL = {"CT", "DE", "MA", "MD", "NH", "NJ", "RI", "VT"}  # too close together on a wide map


class Frame(NamedTuple):
    """The part of the drawing to look at, in drawing units."""

    left: float
    top: float
    width: float
    height: float

    def percent(self, point) -> tuple[float, float]:
        """A place on it, so that a sign can go there however large the map is on a screen."""
        x, y = point
        return float(100 * (x - self.left) / self.width), float(100 * (y - self.top) / self.height)


COUNTRY = Frame(-150, 0, 6150, 3500)
TEXAS = (1500, 1100)  # A map of less than this could be anywhere.
LONG = 3000  # A road this wide gets the whole country.


def drawing(trip=None, sheet: float | None = None) -> dict:
    """What planner/map.svg needs: the country, and the road if there is one.

    On the page the frame shows enough of the country to know where the road is. A `sheet` of paper
    has its own shape, so there the frame fits the road and gets that ratio of width to height.
    `corners` is where the web map should look, and that one fits the road too.
    """
    frame, line, route, signs, corners = COUNTRY, None, "", {}, _corners(COUNTRY)
    if trip:
        line = project(trip.road.points)
        ends = line.min(axis=0), line.max(axis=0)
        frame = _sheet(*ends, sheet) if sheet else _part_of_the_country(*ends)
        corners = _corners(_around(*ends))
        keep = simplify(trip.road.points, tolerance=frame.width / SCALE * 0.1)
        route = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in line[keep])
        signs = _signs(trip, line, frame)
    return {
        "view": " ".join(f"{number:.1f}" for number in frame),
        "ratio": round(frame.width / frame.height, 4),
        "corners": corners,
        "land": _outline()["land"],
        "borders": _outline()["borders"],
        "labels": _state_codes(frame, line),
        "route": route,
        "unit": round(
            frame.width / (1000 if sheet else min(600 * frame.width / frame.height, 1000)), 3
        ),
        **signs,
    }


def project(points) -> np.ndarray:
    """(latitude, longitude) to (x, y). Web Mercator, so that it lines up with the web map."""
    lat, lng = np.asarray(points, dtype=float).T
    return np.column_stack((lng - LEFT, _north(TOP) - _north(lat))) * SCALE


def _north(lat):
    return np.degrees(np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)))


@cache
def _outline() -> dict:
    return json.loads((settings.DATA_DIR / "outline.json").read_text())


def _around(low, high, least=100) -> Frame:
    """A box with the road in its middle, never smaller than about 100 miles."""
    width, height = np.maximum(high - low, least)
    x, y = (low + high) / 2 - (width / 2, height / 2)
    return Frame(float(x), float(y), float(width), float(height))


def _part_of_the_country(low, high) -> Frame:
    return COUNTRY if high[0] - low[0] > LONG else _around(low, high, least=TEXAS)


def _sheet(low, high, ratio: float) -> Frame:
    width, height = np.maximum(high - low, 100) * (1.16, 1.25)  # room for the names
    return _around(low, high, least=(max(width, height * ratio), max(height, width / ratio)))


def _corners(frame: Frame) -> list[list[float]]:
    """The frame for the web map: its south-west and north-east as (longitude, latitude)."""
    left, top, width, height = frame

    def place(x, y):
        north = np.radians(_north(TOP) - y / SCALE)
        lat = np.degrees(2 * np.arctan(np.exp(north)) - np.pi / 2)
        return [round(x / SCALE + LEFT, 4), round(float(lat), 4)]

    return [place(left, top + height), place(left + width, top)]


def _state_codes(frame: Frame, line) -> list[tuple[str, float, float]]:
    """Where the two letters of each state go, except where the road would run through them."""
    unnamed = {"DC"} | (SMALL if frame.width > 2500 else set())
    road = np.empty((0, 2)) if line is None else line[:: max(len(line) // 400, 1)]
    return [
        (code, x, y)
        for code, (x, y) in _outline()["labels"].items()
        if code not in unnamed
        and all(-60 < part < 160 for part in frame.percent((x, y)))
        and np.hypot(*(road - (x, y)).T).min(initial=np.inf) > 0.022 * frame.width
    ]


def _signs(trip, line, frame: Frame) -> dict:
    def placed(point) -> dict[str, float]:
        left, top = frame.percent(point)
        return {"left": round(left, 2), "top": round(top, 2)}

    stops = []
    for stop in trip.fuel.stops:
        station = stop.pump.station
        at = project([(station.lat, station.lng)])[0]
        stops.append(
            {
                "stop": stop,
                **placed(at),
                "along": round(stop.pump.mile / trip.road.length, 2),
                "away": _away(at, line, frame),
            }
        )
    return {
        "ends": [
            {
                "name": spot.name,
                "town": spot.name.split(",")[0],
                **placed(here),
                "side": _side(here, there),
            }
            for spot, here, there in (
                (trip.start, line[0], line[-1]),
                (trip.finish, line[-1], line[0]),
            )
        ],
        "stops": stops,
    }


def _away(at, line, frame: Frame) -> dict | None:
    """If a stop is close to an end of the road: which way to push its sign, and how close it is.

    How close is too close depends on the size of the screen, so the stylesheet decides that.
    `far` is in percent of the width.
    """
    step = min((at - line[0], at - line[-1]), key=lambda step: np.hypot(*step))
    far = 100 * float(np.hypot(*step)) / frame.width
    if far > 15:
        return None
    x, y = step / np.hypot(*step) if far > 0.01 else (0, 1)
    return {"x": round(float(x), 2), "y": round(float(y), 2), "far": round(far, 2)}


def _side(here, there) -> str:
    """Which way a name should lean, so that it stays on the map and off the road."""
    up_or_down = "south" if here[1] > there[1] else "north"
    return f"{up_or_down} {'east' if here[0] > there[0] else 'west'}"
