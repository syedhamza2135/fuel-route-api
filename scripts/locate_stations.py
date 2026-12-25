"""Rebuild data/station_positions.csv: where the truck stops on the price list really are.

You don't need to run this to use the API. The CSV is already in the repo.

The price list has no coordinates. It has a town, and an address like "I-44, EXIT 283 & US-69".
The middle of a town is typically 2 or 3 miles from its truck stops, which is enough to get the
detours wrong. So this looks for something better, best first:

  store  The chain's own store list has that number, or has only one store near that town.
  exit   OpenStreetMap knows where exit 283 on I-44 is.
  road   The place where the two highways in the address cross, or else the point on the one
         highway that is closest to the town.

A station that none of these find is left out, and load_data puts it in the middle of its town.
At the end it says how far off each way is, measured on the stations with a known store number.

    uv run --with pyshp python scripts/locate_stations.py downloads

It keeps about 600 MB of downloads in that folder for the next run. Sources: All The Places
(CC0), OpenStreetMap through Overpass (ODbL) and the US Census Bureau's TIGER/Line (public domain).
"""

import csv
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cache
from itertools import combinations
from operator import itemgetter
from pathlib import Path
from statistics import median

import numpy as np
import shapefile

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from planner.geometry import MILES_PER_DEGREE, miles_between  # noqa: E402
from planner.names import STATES, normalise  # noqa: E402
from planner.regions import region_at  # noqa: E402

DATA = ROOT / "data"
DOWNLOADS = Path(sys.argv[1] if len(sys.argv) > 1 else "downloads")

# Today's store lists, and a year-old copy for the stores that have closed or changed hands since.
STORE_LISTS = "https://alltheplaces-data.openaddresses.io/runs"
RUNS = ("2026-12-12-13-32-53", "2025-12-06-13-33-06")
CHAINS = {  # what the price list calls them, and where All The Places keeps their stores
    r"\b(PILOT|FLYING J|ONE ?9)\b": ("pilot_flying_j",),
    r"\bLOVE'?S\b": ("loves_us",),
    r"^(TA|PETRO)\b|TRAVELCENTERS OF AMERICA": ("travelcenters_of_america_us",),
    r"\bCIRCLE ?K\b": ("circle_k",),
    r"\bKWIK (TRIP|STAR)\b": ("kwik_trip",),
    r"\b7- ?ELEVEN|\bSPEEDWAY\b|\bSTRIPES\b": ("seven_eleven_ca_us", "speedway_us"),
    r"\bMAVERIK|\bKUM (&|AND) GO\b": ("maverik",),
    r"\bCASEY'?S\b": ("caseys_general_store_us",),
    r"\bALLSUP'?S|\bYESWAY\b": ("allsups_yesway_us",),
    r"\bQUIK ?TRIP\b": ("quiktrip_us",),
    r"\bRACE ?TRAC\b": ("race_trac_us",),
    r"\bSHEETZ\b": ("sheetz",),
    r"\bROAD RANGER\b": ("road_ranger_us",),
    r"\bRUTTER'?S\b": ("rutters_us",),
    r"\bTHORNTONS?\b": ("thorntons_us",),
    r"\bDUCK THRU\b": ("duck_thru_us",),
    r"\bKWIK ?FILL\b": ("kwik_fill_us",),
    r"\bROYAL FARMS?\b": ("royal_farms",),
    r"\bHUCK'?S\b": ("hucks_us",),
}

OVERPASS = "https://overpass-api.de/api/interpreter"
STRIPS = ((-125, -104), (-104, -94), (-94, -86), (-86, -80), (-80, -66))  # degrees west to east
EXITS = """[out:json][timeout:600][maxsize:1073741824];
node["highway"="motorway_junction"](24,{west},50,{east})->.exits; .exits out body qt;
way(bn.exits)["highway"]; out body qt;"""

HIGHWAYS = "https://www2.census.gov/geo/tiger/TIGER2025/PRISECROADS"
CENSUS_NUMBERS = dict(
    zip(
        "AL AZ AR CA CO CT DE DC FL GA ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM "
        "NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(),
        "01 04 05 06 08 09 10 11 12 13 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 "
        "36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56".split(),
        strict=True,
    )
)

EXIT = re.compile(r"\bEX(?:ITS?)?\s*#?\s*(\d+)\s*-?\s*([A-F]\b)?")
HIGHWAY = re.compile(r"\b([A-Z]+)?[\s-]*(\d+)(?!\d|(ST|ND|RD|TH)\b)")
MILE_MARKERS = {"MM", "MILE", "MILEPOST", "MARKER", "POST"}

Point = tuple[float, float]
Highway = tuple[str, int]  # ("I", 44), ("US", 69), or ("SR", 9) for anything smaller


@dataclass
class Station:
    id: int
    name: str
    address: str
    state: str
    town: Point

    @property
    def highways(self) -> list[Highway]:
        """'I-44, EXIT 283 & US-69/SR-2' is on I 44, US 69 and SR 2."""
        address = EXIT.sub(" ", self.address)
        found, kind = [], ""
        for part in re.split(r"[&/,]", address):
            if match := HIGHWAY.search(part):
                kind = match[1] or kind  # in US-1/9 the 9 is a US highway too
                if kind and kind not in MILE_MARKERS:
                    found.append((kind if kind in ("I", "US") else "SR", int(match[2])))
        return list(dict.fromkeys(found))


@dataclass
class Store:
    name: str
    number: int | None
    street: str
    state: str | None
    at: Point


@dataclass
class Exit:
    letter: str
    highways: set[Highway]
    state: str
    at: Point
    old: bool  # that was its number once. Massachusetts got new ones in 2020 and 2021.


def main():
    stations = list(price_list())
    ways = {
        "number": ("store", by_store_number),
        "exit": ("exit", by_exit),
        "only": ("store", by_only_store),
        "road": ("road", by_highway),
    }
    rows, how = [], Counter()
    for station in stations:
        for way, (located, find) in ways.items():
            if at := find(station):
                rows.append((station.id, round(at[0], 5), round(at[1], 5), located))
                how[way] += 1
                break
        else:
            how["town"] += 1
    with (DATA / "station_positions.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["opis_id", "lat", "lng", "located"])
        writer.writerows(sorted(rows))
    print(f"{len(stations)} stations: {dict(how)}")

    known = [(station, at) for station in stations if (at := by_store_number(station))]
    print(f"Miles from the store itself, on the {len(known)} stations with a known number:")
    ways["town"] = ("town", lambda station: station.town)
    for way, (_, find) in ways.items():
        if way != "number":
            off = [miles_between(at, other) for station, at in known if (other := find(station))]
            near, far = sum(d <= 1 for d in off), sum(d > 5 for d in off)
            print(
                f"  {way:5} {len(off):5} compared, half are within {median(off):.2f}, "
                f"{near / len(off):.0%} within 1, {far / len(off):.1%} more than 5 off"
            )


def price_list():
    towns = {
        (normalise(row["city"]), row["state"]): (float(row["lat"]), float(row["lng"]))
        for row in read_csv("us_places.csv")
    }
    rows_by_id = defaultdict(list)
    for row in read_csv("fuel-prices.csv"):
        if row["State"].strip() in STATES:
            rows_by_id[int(row["OPIS Truckstop ID"])].append(row)
    for id, rows in rows_by_id.items():
        state = rows[0]["State"].strip()
        if town := towns.get((normalise(rows[0]["City"]), state)):
            names = dict.fromkeys(row["Truckstop Name"].upper().strip() for row in rows)
            yield Station(id, " / ".join(names), rows[0]["Address"].upper(), state, town)


def read_csv(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as file:
        yield from csv.DictReader(file)


# --- The chains' own store lists --------------------------------------------------------------


def by_store_number(station: Station) -> Point | None:
    numbers = {int(number) for number in re.findall(r"#\s*(\d+)", station.name)}
    return next((s.at for s in stores_near(station, 40) if s.number in numbers), None)


def by_only_store(station: Station) -> Point | None:
    """The one store of that chain near that town, or the one on that highway."""
    near = stores_near(station, 8)
    # One company runs TA and Petro, and another 7-Eleven and Speedway.
    brand = station.name.split()[0]
    near = [store for store in near if store.name.upper().startswith(brand)] or near
    numbers = {str(number) for _, number in station.highways}
    on_it = [store for store in near if numbers & set(re.findall(r"\d+", store.street)[1:])]
    for choices in (near, on_it):
        if choices and all(miles_between(choices[0].at, store.at) < 0.3 for store in choices):
            return choices[0].at
    return None


def stores_near(station: Station, within: float) -> list[Store]:
    spiders = [
        name for words, names in CHAINS.items() if re.search(words, station.name) for name in names
    ]
    found = [
        (miles_between(station.town, store.at), i, store)
        for i, store in enumerate(store for spider in spiders for store in stores(spider))
        if store.state in (None, station.state) and abs(store.at[0] - station.town[0]) < 0.6
    ]
    return [store for miles, _, store in sorted(found) if miles <= within]


@cache
def stores(spider: str) -> list[Store]:
    found: dict[object, Store] = {}
    for run in RUNS:
        file = download(f"{STORE_LISTS}/{run}/output/{spider}.geojson", f"{run[:10]}/{spider}.json")
        for feature in json.loads(file.read_text(encoding="utf-8") or "{}").get("features", []):
            about, where = feature["properties"], feature.get("geometry")
            if not where or about.get("addr:country") not in ("US", None):
                continue
            lng, lat = where["coordinates"][:2]
            name, ref = str(about.get("name") or ""), str(about.get("ref") or "")
            # "TA Seymour #0065", "413", or else a reference like "382" or "45408_SHOP"
            number = (
                re.search(r"#\s*(\d+)", name)
                or re.fullmatch(r"(\d+)", name)
                or re.fullmatch(r"(\d+)(_\w+)?", ref)
            )
            store = Store(
                name=name,
                number=int(number[1]) if number else None,
                street=str(about.get("addr:street_address") or ""),
                state=about.get("addr:state"),
                at=(lat, lng),
            )
            found.setdefault(store.number or (round(lat, 2), round(lng, 2)), store)
    return list(found.values())


# --- Highway exits ----------------------------------------------------------------------------


def by_exit(station: Station) -> Point | None:
    wanted, found = set(station.highways), []
    for number, letter in EXIT.findall(station.address):
        for exit in exits()[int(number)]:
            miles = miles_between(station.town, exit.at)
            if miles > 30 or not numbers(exit.highways) & numbers(wanted):
                continue
            # The list says US-80 where it means I-80, so the kind of highway may differ. A truck
            # stop can be far from the town in its address, but then the rest has to be right.
            exact, home, far = exit.highways & wanted, exit.state == station.state, miles > 15
            if not far or (exact and home):
                other_letter = bool(letter) and letter != exit.letter
                doubts = (not home, not exact, far, other_letter, exit.old, miles)
                found.append((doubts, int(number), exit))
    if not found:
        return None
    _, number, best = min(found, key=itemgetter(0))
    # Each direction has its own ramp. Take the middle of them.
    ramps = [
        exit.at
        for exit in exits()[number]
        if exit.highways & best.highways
        and exit.old == best.old
        and miles_between(exit.at, best.at) < 1.5
    ]
    return tuple(np.mean(ramps, axis=0).tolist())


def numbers(highways: set[Highway]) -> set[int]:
    return {number for _, number in highways}


@cache
def exits() -> dict[int, list[Exit]]:
    points, highways = {}, defaultdict(set)
    for west, east in STRIPS:
        query = urllib.parse.urlencode({"data": EXITS.format(west=west, east=east)}).encode()
        file = download(OVERPASS, f"exits/{west}_{east}.json", query)
        for thing in json.loads(file.read_text(encoding="utf-8"))["elements"]:
            tags = thing.get("tags", {})
            if thing["type"] == "node":
                at = thing["lat"], thing["lon"]
                points[thing["id"]] = at, tags.get("ref", ""), tags.get("old_ref", "")
            elif tags["highway"] != "motorway_link":
                refs = re.findall(r"\b([A-Z]+)[\s-]*(\d+)", tags.get("ref", ""))
                on = {(kind if kind in ("I", "US") else "SR", int(number)) for kind, number in refs}
                for node in thing["nodes"]:
                    highways[node] |= on
    states = region_at([at for at, _, _ in points.values()])
    found = defaultdict(list)
    for (node, (at, *refs)), state in zip(points.items(), states, strict=True):
        for ref, old in zip(refs, (False, True), strict=True):
            for number, letter in re.findall(r"(\d+)\s*-?\s*([A-Z])?", ref.upper()):
                found[int(number)].append(Exit(letter, highways[node], state, at, old))
    return found


# --- Highways ---------------------------------------------------------------------------------


def by_highway(station: Station) -> Point | None:
    lines = [dots for highway in station.highways if len(dots := highway_near(station, highway))]
    crossings = [found for one, two in combinations(lines, 2) if len(found := crossing(one, two))]
    for dots in crossings + lines:
        miles = from_town(station, dots)
        if miles.min() <= 8:
            return tuple(dots[miles.argmin()].tolist())
    return None


def crossing(one: np.ndarray, two: np.ndarray, within: float = 0.08) -> np.ndarray:
    """The points of `one` where `two` is right there."""
    scale = np.array([MILES_PER_DEGREE, MILES_PER_DEGREE * np.cos(np.radians(one[0, 0]))])
    near = np.zeros(len(one), bool)
    for part in np.array_split(two, len(two) // 500 + 1):
        gap = (one[:, None] - part) * scale
        near |= ((gap**2).sum(axis=2) < within**2).any(axis=1)
    return one[near]


def from_town(station: Station, dots: np.ndarray) -> np.ndarray:
    north, east = (dots - station.town).T * MILES_PER_DEGREE
    return np.hypot(north, east * np.cos(np.radians(station.town[0])))


def highway_near(station: Station, highway: Highway, within: float = 12) -> np.ndarray:
    """Points every 0.1 mile or less along that highway, around the town."""
    kind, number = highway
    # People write SR-285 for US 285 and the other way round, so take either if need be.
    for name in (kind, *{"US": ("SR",), "SR": ("US",)}.get(kind, ())):
        lines = highways(station.state).get((name, number), [])
        close = [line[from_town(station, line) <= within] for line in lines]
        if dots := [line for line in close if len(line)]:
            return np.concatenate(dots)
    return np.empty((0, 2))


@cache
def highways(state: str) -> dict[Highway, list[np.ndarray]]:
    name = f"tl_2025_{CENSUS_NUMBERS[state]}_prisecroads.zip"
    file = download(f"{HIGHWAYS}/{name}", f"census/{name}")
    found = defaultdict(list)
    with shapefile.Reader(str(file)) as reader:
        for road in reader.iterShapeRecords(fields=["FULLNAME", "RTTYP"]):
            number = re.search(r"\d+", road.record["FULLNAME"] or "")
            kind = {"I": "I", "U": "US", "S": "SR", "C": "SR"}.get(road.record["RTTYP"])
            if number and kind:
                line = np.array(road.shape.points)[:, ::-1]
                found[kind, int(number[0])].append(every_tenth(line))
    return found


def every_tenth(line: np.ndarray) -> np.ndarray:
    """Add points so that none are more than 0.1 mile apart."""
    steps = np.hypot(*np.diff(line, axis=0).T) * MILES_PER_DEGREE
    marks = np.concatenate(([0], steps.cumsum()))
    wanted = np.union1d(marks, np.arange(0, marks[-1], 0.1))
    return np.column_stack([np.interp(wanted, marks, column) for column in line.T])


def download(url: str, name: str, form: bytes | None = None) -> Path:
    """The file at this address, or the copy from last time."""
    file = DOWNLOADS / name
    if not file.exists():
        print(f"Downloading {name}")
        request = urllib.request.Request(url, form, {"User-Agent": "fuel-route-api/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=900) as answer:
                body = answer.read()
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            body = b""  # that chain was not collected yet a year ago
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(body)
    return file


if __name__ == "__main__":
    main()
