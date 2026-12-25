"""Rebuild data/regions.npz and data/outline.json, the two maps of the lower 48 states.

You don't need to run this to use the API. Both files are already in the repo.

- regions.npz is a picture. Each pixel says which state it is in, or Canada, or Mexico.
- outline.json is the same country as lines, for drawing maps.

States are from the US Census Bureau through https://github.com/topojson/us-atlas and countries
are from Natural Earth. Both are public domain.

    curl -O https://cdn.jsdelivr.net/npm/us-atlas@3/states-10m.json
    curl -O https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_0_countries.geojson
    python scripts/build_regions.py states-10m.json ne_10m_admin_0_countries.geojson
"""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent))
from planner.geometry import simplify
from planner.names import STATE_CODES
from planner.regions import CELL, SHAPE, SOUTH, WEST
from planner.web.atlas import project

DATA = Path(__file__).resolve().parent.parent / "data"
LEFT_OUT = {"ALASKA", "HAWAII"}  # no road there that stays in the USA


def main(states_file, countries_file):
    topology = json.loads(Path(states_file).read_text())
    arcs = read_arcs(topology)
    states = {
        STATE_CODES[name]: shape
        for shape in topology["objects"]["states"]["geometries"]
        if (name := shape["properties"]["name"].upper()) in STATE_CODES.keys() - LEFT_OUT
    }
    countries = {
        shape["properties"]["ADMIN"]: shape["geometry"]
        for shape in json.loads(Path(countries_file).read_text(encoding="utf-8"))["features"]
    }

    names = ["", "Canada", "Mexico", *sorted(states)]
    grid = np.zeros(SHAPE, np.uint8)
    for name in names[1:]:
        inside = np.zeros(SHAPE, bool)
        for ring in rings(states[name], arcs) if name in states else outer_rings(countries[name]):
            paint(inside, ring)
        grid[inside] = names.index(name)  # states go on top of the countries
    np.savez_compressed(DATA / "regions.npz", grid=grid, names=np.array(names))

    # A line between two states is used by both of them. One used once is the edge of the country.
    used = Counter(
        abs_arc(i) for shape in states.values() for ring in arc_rings(shape) for i in ring
    )
    shared = [arcs[i] for i, times in used.items() if times > 1]
    nation = [
        ring
        for shape in topology["objects"]["nation"]["geometries"]
        for ring in rings(shape, arcs)
        if ring[:, 1].min() > WEST and ring[:, 0].min() > SOUTH and len(ring) > 8
    ]
    outline = {
        "land": path(nation, closed=True),
        "borders": path(shared),
        "labels": {name: label_spot(grid == names.index(name)) for name in sorted(states)},
    }
    (DATA / "outline.json").write_text(json.dumps(outline, separators=(",", ":")))
    for name in ("regions.npz", "outline.json"):
        print(f"{name}: {(DATA / name).stat().st_size / 1024:.0f} KB")


def read_arcs(topology):
    """TopoJSON keeps every border once, as small steps from the last point."""
    scale, move = (np.array(topology["transform"][key]) for key in ("scale", "translate"))
    return [np.cumsum(arc, axis=0)[:, ::-1] * scale[::-1] + move[::-1] for arc in topology["arcs"]]


def arc_rings(shape):
    polygons = shape["arcs"] if shape["type"] == "MultiPolygon" else [shape["arcs"]]
    return [ring for polygon in polygons for ring in polygon]


def abs_arc(i):
    return i if i >= 0 else ~i  # a negative number means "this arc, backwards"


def rings(shape, arcs):
    for ring in arc_rings(shape):
        yield np.concatenate([arcs[i] if i >= 0 else arcs[~i][::-1] for i in ring])


def outer_rings(geometry):
    polygons = geometry["coordinates"]
    for polygon in polygons if geometry["type"] == "MultiPolygon" else [polygons]:
        yield np.array(polygon[0])[:, ::-1]


def paint(inside, ring):
    """Flip every pixel inside this ring, so that a ring inside a ring comes out as a hole."""
    row, column = ((ring - [SOUTH, WEST]) / CELL - 0.5).T  # pixel centres are whole
    next_row, next_column = np.roll(row, -1), np.roll(column, -1)
    first = np.clip(np.ceil(np.minimum(row, next_row)), 0, SHAPE[0]).astype(int)
    after = np.clip(np.ceil(np.maximum(row, next_row)), 0, SHAPE[0]).astype(int)

    # Every place where the ring crosses the middle of a row of pixels.
    count = after - first
    edge = np.repeat(np.arange(len(ring)), count)
    at_row = first[edge] + np.arange(len(edge)) - np.repeat(np.cumsum(count) - count, count)
    share = (at_row - row[edge]) / (next_row - row)[edge]
    at_column = column[edge] + share * (next_column - column)[edge]
    at_column = np.clip(np.ceil(at_column), 0, SHAPE[1]).astype(int)

    # Going right along a row, each crossing takes you in or out.
    crossings = np.zeros((SHAPE[0], SHAPE[1] + 1), np.int32)
    np.add.at(crossings, (at_row, at_column), 1)
    inside ^= crossings.cumsum(axis=1)[:, :-1] % 2 == 1


def path(lines, closed=False):
    """SVG path data, in the units that planner.web.atlas draws in."""
    parts = []
    for line in lines:
        keep = simplify(line, 0.8)
        spots = np.round(project(line[keep])).astype(int)
        steps = np.diff(spots, axis=0)
        steps = steps[(steps != 0).any(axis=1)]
        if len(steps):
            moves = "".join(f"{x:+d}{y:+d}" for x, y in steps).replace("+", " ")
            parts.append(f"M{spots[0][0]} {spots[0][1]}l{moves.strip()}" + ("z" if closed else ""))
    return "".join(parts).replace(" -", "-")


def label_spot(inside):
    """The point farthest from any border: peel the state like an onion and take the core."""
    rows, columns = (np.flatnonzero(inside.any(axis=axis)) for axis in (1, 0))
    corner = np.array([rows[0], columns[0]])
    inside = np.pad(inside[rows[0] : rows[-1] + 1, columns[0] : columns[-1] + 1], 1)
    while True:
        core = inside.copy()
        for axis, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
            core &= np.roll(inside, step, axis)
        if not core.any():
            pixel = corner + np.argwhere(inside).mean(axis=0) - 1
            spot = project(np.array([(pixel + 0.5) * CELL + [SOUTH, WEST]]))[0]
            return [int(value) for value in np.round(spot)]
        inside = core


if __name__ == "__main__":
    main(*sys.argv[1:])
