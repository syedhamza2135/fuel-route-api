"""Check data/station_positions.csv against the price list, and exit with 1 if something is wrong.

    python scripts/audit_stations.py

It needs only what is in data/ and numpy, no downloads. scripts/locate_stations.py takes the
shared helpers from here, so both read names, addresses and state lines the same way.
"""

import csv
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent.parent / "data"

MILES_PER_DEGREE = np.radians(1) * 3958.8  # going north. Going east it shrinks with latitude.
SOUTH, WEST, CELL = 24.0, -125.0, 0.02  # the corner and pixel size of regions.npz, in degrees
STATES = set(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
    "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)
SHORT_FORMS = {
    "ST": "SAINT", "STE": "SAINTE", "FT": "FORT", "MT": "MOUNT",
    "N": "NORTH", "S": "SOUTH", "E": "EAST", "W": "WEST",
}  # fmt: skip

EXIT = re.compile(r"\bEX(?:ITS?)?\s*#?\s*(\d+)\s*-?\s*([A-F]\b)?")
HIGHWAY = re.compile(r"\b([A-Z]+)?[\s-]*(\d+)(?!\d|(ST|ND|RD|TH)\b)")
MILE_MARKERS = {"MM", "MILE", "MILEPOST", "MARKER", "POST"}

# Words that many unrelated businesses share, so they don't say which one is meant.
GENERIC = set(
    "TRAVEL TRAVELPLAZA CENTER CENTRE CTR PLAZA STOP STOPPING TRUCK TRUCKSTOP AUTO FUEL FUELS "
    "FOOD FOODS MART MARKET MINI STORE STORES SHOP EXPRESS SUPER GAS OIL PETROLEUM SERVICE "
    "SERVICES STATION CONVENIENCE DELI GRILL RESTAURANT CAFE PLUS CITY THE OF AND INC LLC LTD CO "
    "CORP COMPANY NO USA N S E W".split()
)
# Fuel brands on thousands of forecourts. "SHELL" alone does not say which business it is.
BRANDS = set(
    "SHELL EXXON MOBIL BP CHEVRON TEXACO VALERO SUNOCO MARATHON CITGO PHILLIPS CONOCO 66 76 "
    "SINCLAIR CENEX GULF AMOCO ARCO IRVING MURPHY CUMBERLAND WAWA SPEEDWAY".split()
)
# Names that belong to one company, for telling whether two stations are the same business.
SAME_COMPANY = (
    r"\b(PILOT|FLYING J|ONE ?9)\b",
    r"^TA\b|^PETRO\b(?![ -]*(CARD|SERVE|MART|PLAZA|USA|CANADA))|TRAVELCENTERS OF AMERICA",
    r"\b7- ?ELEVEN|\bSPEEDWAY\b|\bSTRIPES\b",
    r"\bKWIK (TRIP|STAR)\b",
    r"\bMAVERIK|\bKUM (&|AND) GO\b",
)

# More than 15 miles from town with nothing in the CSV to back it up. Each was looked up in the
# downloaded lists and roads, and this is what they say.
KNOWN_FAR = {
    159: "Pilot's own list has #87 at 1050 US 301 South, filed under Jacksonville (exit 343)",
    1829: "Pilot's own list has #96 at 3051 State Rd 60, the Yeehaw Junction turnpike exit 193",
    2034: "TA's own list has #0187 at 4000 I-80 Service Road in Burns, the listed exit 377",
    3464: "exit 71 of I-84 as listed, with a Sinclair there. The row names no other road",
    3585: "the Chevron list has a Lovelock station at Rye Patch, which is the listed exit 129",
    3817: "the Valero list has a FASTMARKET in Colorado Springs at Baptist Road, exit 158",
    4700: "exit 290 of I-80 as listed. The row names no other road, and no list has it",
    6221: "Love's own list has #214 at 1300 Horizon Blvd, El Paso",
    6327: "TA's own list has Petro #0312 at 722 Watt Road, Knoxville",
    6823: "TA's own list has Petro #0301 at 1295 Horizon Blvd, El Paso",
    7534: "TA's own list has TA Baldwin #0247 at the listed exit 343 and US-301",
    9675: "Pilot's own list has #722 at 800 Watt Rd, Knoxville",
    9803: "TA's own list has #0269 at 615 Watt Road, Knoxville, the listed exit 369",
    52656: "exit 87 of I-10 as listed. The row names no other road, and no list has it",
    64059: "WEAK: exit 44 of I-20 as listed, 29 miles south of Springhill. No list confirms it",
    64706: "exit 69 of I-65 as listed, which is Brewton's exit although the town is 15 miles off",
    65350: "exit 1 of I-295 as listed, with a Phillips 66 there. The listed town looks wrong",
    65836: "Pilot's own list has #434 at 2400 Alliance Gateway Fwy, Fort Worth",
    66237: "two lists have Route 66 Travel Center at 14314 Central Ave SW, Albuquerque",
    66597: "exit 90 of I-16 at US-1 as listed, with a Chevron there filed under Twin City",
    66676: "exit 108 of I-40 as listed, which is the turnoff for Geary and Watonga",
    66843: "Pilot's own list has Flying J #728 at 1301 Horizon Blvd, El Paso",
    67296: "Love's own list has #340 at 12501 Apex Great Basin Pkwy, Las Vegas",
    67965: "exit 69 of I-65 as listed, which is Brewton's exit although the town is 15 miles off",
    69558: "the Valero list has VALERO 2741070, the same number, at 11380 Shaenfield Rd",
    70284: "WEAK: exit 3 of I-395 as listed, which does not pass Corinth. No list confirms it",
    70680: "exit 215B of I-17 as listed. The row names no other road, and no list has it",
    70753: "exit 211 of I-44 as listed, the turnoff for Drumright",
    71124: "Love's own list has #761 at 17110 Brandy Branch Rd, Jacksonville",
    71250: "exit 219 of I-40 as listed. The row names no other road, and no list has it",
    71404: "exit 215B of I-17 as listed. The row names no other road, and no list has it",
    71714: "RaceTrac's own list has #2576 at 19995 SW 177th Ave, Miami, at SR-997 and SR-994",
    72308: "RaceTrac's own list has #2609 at 3010 E State Rd 60, Okeechobee",
    72493: "the Valero list has Chiricahua Apache Plaza at 20885 Frontage Rd, Deming",
    73063: "exit 135 of I-35 at US-61 as listed",
}


def spelled(city: str) -> str:
    """A town with its short forms written out: 'S. Coffeyville' is 'SOUTH COFFEYVILLE'."""
    text = unicodedata.normalize("NFKD", city).encode("ascii", "ignore").decode().upper()
    found = re.findall(r"[A-Z0-9]+", re.sub(r"['`]|(?<=\b[A-Z])\.(?=[A-Z]\b)", "", text))
    if len(found) > 1 and found[0] == "THE":
        del found[0]
    return " ".join([*(SHORT_FORMS.get(word, word) for word in found[:-1]), *found[-1:]])


def normalise(city: str) -> str:
    """The key to look a town up by. 'Mc Allen' and 'McAllen' match, as in planner/names.py."""
    return spelled(city).replace(" ", "")


def words(name: str) -> set[str]:
    """'BIG'S #304' is {"BIGS", "304"}."""
    return set(re.findall(r"[A-Z0-9]+", re.sub(r"[.'`’]", "", name.upper())))


def companies(name: str) -> set[str]:
    """What a station is called, cut down to the part that says whose it is."""
    found = set()
    for one in name.upper().split(" / "):
        chains = {pattern for pattern in SAME_COMPANY if re.search(pattern, one)}
        own = {word for word in words(one) - GENERIC if not word.isdigit()}
        found |= chains or own or words(one)
    return found


def can_share(one: dict, two: dict) -> bool:
    """Can these two stations on the price list be one and the same store?"""
    if not companies(one["name"]) & companies(two["name"]):
        return False
    a, b = (set(re.findall(r"#\s*(\d+)", station["name"])) for station in (one, two))
    if not a or not b or a & b:
        return True
    # Two numbers are two stores, unless the price list puts both in the very same place, like
    # the two sides of a turnpike plaza.
    here, there = (
        (normalise(s["city"]), s["state"], set(highways_in(s["address"]))) for s in (one, two)
    )
    return here == there


def highways_in(address: str) -> list[tuple[str, int]]:
    """'I-44, EXIT 283 & US-69/SR-2' is on I 44, US 69 and SR 2."""
    found, kind = [], ""
    for part in re.split(r"[&/,]", EXIT.sub(" ", address.upper())):
        if match := HIGHWAY.search(part):
            kind = match[1] or kind  # in US-1/9 the 9 is a US highway too
            if kind and kind not in MILE_MARKERS:
                found.append((kind if kind in ("I", "US") else "SR", int(match[2])))
    return list(dict.fromkeys(found))


def on_listed_highway(street: str, address: str) -> bool:
    """'13489 Interstate 35 S' is on the I-35 of the address. 13489 is only the house number."""
    street = re.sub(r"^\s*\d+[A-Z]?\s+", "", street.upper())
    return bool({int(n) for n in re.findall(r"\d+", street)} & {n for _, n in highways_in(address)})


def miles_between(a, b) -> float:
    """In a straight line, close enough for anything inside one country."""
    north = (b[0] - a[0]) * MILES_PER_DEGREE
    east = (b[1] - a[1]) * MILES_PER_DEGREE * np.cos(np.radians((a[0] + b[0]) / 2))
    return float(np.hypot(north, east))


def region_at(points) -> list[str]:
    """ "TX", "Canada", "Mexico", or "" for anywhere else, for each point."""
    with np.load(DATA / "regions.npz") as file:
        grid, names = file["grid"], file["names"].tolist()
    row, column = np.floor((np.asarray(points) - [SOUTH, WEST]) / CELL).astype(int).T
    inside = (row >= 0) & (row < grid.shape[0]) & (column >= 0) & (column < grid.shape[1])
    found = np.zeros(len(row), int)
    found[inside] = grid[row[inside], column[inside]]
    return [names[i] for i in found]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def towns() -> dict[tuple[str, str], tuple[float, float]]:
    return {
        (normalise(row["city"]), row["state"]): (float(row["lat"]), float(row["lng"]))
        for row in read_csv(DATA / "us_places.csv")
    }


def price_list() -> dict[int, dict]:
    """The US stations on the price list, one for each ID, with every name it goes by."""
    found: dict[int, dict] = {}
    for row in read_csv(DATA / "fuel-prices.csv"):
        state = row["State"].strip()
        if state in STATES:
            station = found.setdefault(
                int(row["OPIS Truckstop ID"]),
                {
                    "names": {},
                    "address": row["Address"].upper(),
                    "city": spelled(row["City"]),
                    "state": state,
                },
            )
            station["names"][row["Truckstop Name"].upper().strip()] = None
    for station in found.values():
        station["name"] = " / ".join(station.pop("names"))
    return found


def outside_state(rows: list[dict], stations: dict[int, dict]) -> list[int]:
    """The IDs of points that are more than 3 miles from any part of their state."""
    points = np.array([(float(row["lat"]), float(row["lng"])) for row in rows])
    wrong = []
    for row, at, region in zip(rows, points, region_at(points), strict=True):
        state = stations[int(row["opis_id"])]["state"]
        if region != state:
            steps = np.arange(-3, 3.1, 0.5)
            north, east = (grid.ravel() for grid in np.meshgrid(steps, steps))
            near = np.hypot(north, east) <= 3
            shrink = np.array([1, np.cos(np.radians(at[0]))]) * MILES_PER_DEGREE
            around = at + np.column_stack([north[near], east[near]]) / shrink
            if state not in region_at(around):
                wrong.append(int(row["opis_id"]))
    return wrong


def audit(rows: list[dict]) -> tuple[list[str], list[str]]:
    """What is wrong with these positions, and which far ones are accepted, and why."""
    stations, places = price_list(), towns()
    problems, far = [], []
    ids = Counter(int(row["opis_id"]) for row in rows)
    problems += [f"{id} is listed {n} times" for id, n in ids.items() if n > 1]
    problems += [f"{id} is not on the price list" for id in ids if id not in stations]
    rows = [row for row in rows if int(row["opis_id"]) in stations]
    for id, station in stations.items():
        # Without a row, load_data puts a station in the middle of its town.
        if id not in ids and (normalise(station["city"]), station["state"]) not in places:
            problems.append(f"{id} {station['name']} has no position")

    problems += [
        f"{id} is more than 3 miles outside its state" for id in outside_state(rows, stations)
    ]

    for row in rows:
        id = int(row["opis_id"])
        station = stations[id]
        town = places.get((normalise(station["city"]), station["state"]))
        if town is None:
            continue
        miles = miles_between(town, (float(row["lat"]), float(row["lng"])))
        if miles <= 15:
            continue
        what = f"{id} {station['name']}, {station['city']} {station['state']}: {miles:.1f} miles"
        if miles <= 25 and on_listed_highway(row["street"], station["address"]):
            far.append(f"{what}, its street '{row['street']}' is on a listed highway")
        elif id in KNOWN_FAR:
            far.append(f"{what}, {KNOWN_FAR[id]}")
        else:
            problems.append(f"{what} from town and nothing supports it ({row['located']})")

    shops = [row for row in rows if row["located"] == "store"]
    shops.sort(key=lambda row: float(row["lat"]))
    for i, one in enumerate(shops):
        for two in shops[i + 1 :]:
            if float(two["lat"]) - float(one["lat"]) > 0.001:
                break
            at = [(float(row["lat"]), float(row["lng"])) for row in (one, two)]
            a, b = (stations[int(row["opis_id"])] for row in (one, two))
            if miles_between(*at) < 0.03 and not can_share(a, b):
                problems.append(
                    f"{a['name']} and {b['name']} share a store point "
                    f"({one['opis_id']}, {two['opis_id']})"
                )
    return problems, far


def main() -> int:
    rows = read_csv(DATA / "station_positions.csv")
    stations = price_list()
    problems, far = audit(rows)
    located = Counter(row["located"] for row in rows)
    located["town"] = len(stations) - len(rows)
    print(f"{len(stations)} US stations on the price list: {dict(located)}")
    print(f"{sum(bool(row['street']) for row in rows)} have a street address")
    print(f"{len(far)} are more than 15 miles from their town, with a reason:")
    for line in far:
        print(f"  {line}")
    print(f"{len(problems)} problems")
    for line in problems:
        print(f"  {line}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
