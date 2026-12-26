"""The trip as one picture, to look at anywhere: what it costs, the map, and a table of the stops.

Everything is in pixels, on a sheet 1,000 wide.
"""

from ..templatetags.fuel import exit_number
from .atlas import drawing
from .headline import cheapest

SIGN = 100  # how high the part with the total is
MAP = 625
ROW = 52
TABLE = SIGN + MAP + 26  # where the table of the stops begins
APART = 26  # a stop's sign and the dot at the end of the road should be this far apart


def picture_height(trip) -> int:
    """So that a page can keep the place free until the picture is there."""
    return TABLE + _columns(trip)[1] * ROW + 30


def _columns(trip) -> tuple[int, int]:
    """How many columns the table of the stops has, and how many stops go in one."""
    stops = len(trip.fuel.stops)
    columns = 2 if stops > 6 else 1
    return columns, -(-stops // columns)


def picture(trip) -> dict:
    """What planner/picture.svg needs on top of the map."""
    atlas = drawing(trip, sheet=1000 / MAP)
    stops = trip.fuel.stops
    columns, in_a_column = _columns(trip)
    width = 944 if columns == 1 else 452
    dip = cheapest(trip) if stops else None
    title = f"{trip.start.name} to {trip.finish.name}"
    return {
        "map": atlas,
        "dip": dip if dip and dip.pump.listed else None,
        "picture": {
            "map": SIGN,
            "table": SIGN + MAP,
            "title": title,
            "title_size": min(32, 1240 // len(title)),  # next to the total
            "ends": [_end(end) for end in atlas["ends"]],
            "stops": [_stop(sign) for sign in atlas["stops"]],
            "rows": [
                {
                    "stop": stop,
                    "x": 28 + 492 * (i // in_a_column),
                    "y": TABLE + ROW * (i % in_a_column),
                    "width": width,
                    "about": _about(stop, letters=90 if columns == 1 else 36),
                    "board": (board := 66 if stop.pump.listed else 114),
                    "board_middle": board / 2,
                    "ruled": i % in_a_column > 0,
                }
                for i, stop in enumerate(stops)
            ],
            "foot": picture_height(trip) - 20,
            "height": picture_height(trip),
            "source": trip.road.source.split(",")[0],
        },
    }


def _about(stop, letters: int) -> str:
    """Where the station is and what it is called. The exit goes first if there is no room."""
    station, mile = stop.pump.station, f"Mile {stop.pump.mile:,.0f}"
    text = f"{mile}, {station.name}"
    if exit_ := exit_number(station.address):
        longer = f"{mile}, exit {exit_}, {station.name}"
        text = longer if len(longer) <= letters else text
    return text if len(text) <= letters else text[: letters - 1].rstrip(" ,") + "…"


def _place(left: float, top: float) -> dict:
    return {"x": round(10 * left, 1), "y": round(SIGN + MAP * top / 100, 1)}


def _stop(sign: dict) -> dict:
    at = _place(sign["left"], sign["top"])
    if away := sign["away"]:
        push = max(0, APART - 10 * away["far"])
        at = {"x": round(at["x"] + away["x"] * push, 1), "y": round(at["y"] + away["y"] * push, 1)}
    return {"stop": sign["stop"], **at}


def _end(end: dict) -> dict:
    """The dot, and the name that leans the way it should."""
    east = "east" in end["side"]
    return {
        "name": end["name"],
        "anchor": "end" if east else "start",
        "shift": 10 if east else -10,
        "lift": 36 if "south" in end["side"] else -24,
        **_place(end["left"], end["top"]),
    }
