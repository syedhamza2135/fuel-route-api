"""The road seen from the side, where its height is the price of a gallon.

The surface is the highest smooth line that stays under every price, so it dips where fuel is
cheap. Everything is in percent of the picture, so that the browser can stretch it to any size.
"""

import math
from itertools import pairwise

import numpy as np

from ..names import STATES
from .headline import cheapest

SAMPLES = 240
EMPTY = 120  # miles without a listed price that are worth a warning
FLOOR, CEILING = 40, 77  # percent of the picture between the lowest and the highest road
MARGIN = 6  # percent of the picture before the start and after the finish
LEAST = 0.4  # dollars. A road where prices barely differ should look flat.
BUTTON = 22  # percent of the picture that the truck and its button need on each side
STEPS = (0.1, 0.25, 0.5, 1.0)  # dollars between the lines behind the road
WIDTH, HEIGHT, AXLES = 1440, 430, 116  # pixels, to park the truck. The script does it exactly.


def profile(trip) -> dict:
    length = trip.road.length
    west = trip.finish.lng < trip.start.lng  # then it runs right to left, like on the map
    miles = np.linspace(0, length, SAMPLES + 1)
    empty = _empty(trip.fuel.pumps, length)
    surface = _surface(miles, *_known(trip), length)
    low = surface.min()
    scale = (CEILING - FLOOR) / max(surface.max() - low, LEAST)

    def across(mile):
        part = MARGIN + (100 - 2 * MARGIN) * mile / length
        return round(float(100 - part if west else part), 2)

    def up(price):
        return round(float(FLOOR + (price - low) * scale), 2)

    def span(start, end):
        left, right = sorted((across(start), across(end)))
        return {"left": left, "width": round(right - left, 2)}

    heights = [up(price) for price in surface]
    line = "L".join(f"{across(mile)} {100 - y:.2f}" for mile, y in zip(miles, heights, strict=True))
    begin, end = (100, 0) if west else (0, 100)
    line = f"{begin} {100 - heights[0]:.2f}L{line}L{end} {100 - heights[-1]:.2f}"
    top = low + (99 - FLOOR) / scale
    dip = cheapest(trip) if trip.fuel.stops else None
    step = next(s for s in STEPS if (top - low) / s <= 2.5 or s == STEPS[-1])
    first = np.ceil(low / step) * step
    dip_mile = dip.pump.mile if dip else 0
    truck = _parked(across(dip_mile), heights[::-1] if west else heights)
    return {
        "west": west,
        "dip": round(float(np.interp(dip_mile, miles, heights)) / 100, 3),
        "surface": f"M{line}",
        "sky": f"M{line}L{end} -1L{begin} -1Z",
        "earth": f"M{line}L{end} 101L{begin} 101Z",
        # A line of no length with round ends is a dot, and it stays round when stretched.
        "dots": "".join(
            f"M{across(p.mile)} {100 - up(p.price):.1f}h0"
            for p in trip.fuel.pumps
            if p.price <= top
        ),
        "prices": [
            {
                "dollars": price,
                "up": up(price),
                "down": 100 - up(price),
                "side": _clear_side(up(price), heights[::-1] if west else heights, truck["left"]),
            }
            for price in np.arange(first, top, step).tolist()
        ],
        "states": [
            {"code": code, "name": STATES[code], **span(start, end)}
            for code, start, end in trip.states
        ],
        "empty": [
            {**span(start, end), "up": up(np.interp(np.linspace(start, end), miles, surface).min())}
            for start, end in empty
        ],
        "stops": [
            {
                "stop": stop,
                "dip": stop.pump.listed and stop is dip,
                "left": across(stop.pump.mile),
                "up": round(float(np.interp(stop.pump.mile, miles, heights)), 2),
            }
            for stop in trip.fuel.stops
        ],
        "ends": [
            {"name": spot.name.split(",")[0], "left": across(mile)}
            for spot, mile in ((trip.start, 0), (trip.finish, length))
            if abs(across(mile) - truck["left"]) > BUTTON
        ],
        "truck": truck,
        "for_scripts": {
            "west": west,
            "margin": MARGIN,
            "heights": heights,
            "low": round(float(low), 4),
            "floor": FLOOR,
            "scale": round(float(scale), 4),
        },
    }


def closed_road() -> dict:
    """What the page shows when there is no trip: a flat road that ends at a fence."""
    flat = f"0 {100 - FLOOR}L100 {100 - FLOOR}"
    return {
        "west": True,
        "surface": f"M{flat}",
        "sky": f"M{flat}L100 -1L0 -1Z",
        "earth": f"M{flat}L100 101L0 101Z",
        "dip": FLOOR / 100,
        "empty": [{"left": 0, "width": 34, "up": FLOOR}],
        "truck": {"left": 52, "up": FLOOR, "lean": 0},
    }


def _empty(pumps, length: float) -> list[tuple[float, float]]:
    """The parts of the road where the price list has nothing for a long time."""
    marks = [0.0, *(pump.mile for pump in pumps), length]
    return [(start, end) for start, end in pairwise(marks) if end - start > EMPTY]


def _known(trip) -> tuple[np.ndarray, np.ndarray]:
    """Prices along the road. From one station to the next, it goes straight."""
    pumps = trip.fuel.pumps or [stop.pump for stop in trip.fuel.stops[:1]]
    miles = np.array([pump.mile for pump in pumps] or [0.0])
    prices = np.array([pump.price for pump in pumps] or [0.0])
    between = np.linspace(0, trip.road.length, 2 * SAMPLES)
    return (
        np.concatenate((miles, between)),
        np.concatenate((prices, np.interp(between, miles, prices))),
    )


def _surface(miles, known, prices, length: float) -> np.ndarray:
    """Dips are parabolas that hang from the cheap stations. The hills between them are rounded."""
    rise = max(np.ptp(prices), LEAST) * 0.5
    hollow = rise / (0.085 * length) ** 2
    crest = rise / (0.045 * length) ** 2
    dips = (prices + hollow * (miles[:, None] - known) ** 2).min(axis=1)
    apart = (miles[:, None] - miles) ** 2
    return ((dips[:, None] + crest * apart).min(axis=0) - crest * apart).max(axis=1)


def _clear_side(up: float, heights: list[float], truck: float) -> str:
    """Where a price can stand next to the road, and not in it or behind the truck."""
    sides = (("right", heights[-1], 100 - truck), ("left", heights[0], truck))
    return next((side for side, road, room in sides if up > road + 5 and room > BUTTON), "")


def _parked(left: float, heights: list[float]) -> dict:
    """Both axles stand on the road. `heights` go from the left to the right of the picture."""
    half = 50 * AXLES / WIDTH
    places = np.linspace(MARGIN, 100 - MARGIN, len(heights))
    front, back = np.interp((left - half, left + half), places, heights)
    lean = math.degrees(math.atan2((front - back) * HEIGHT / 100, AXLES))
    return {"left": left, "up": round(float(front + back) / 2, 2), "lean": round(lean, 2)}
