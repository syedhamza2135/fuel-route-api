"""Rebuild data/station_positions.csv: where the truck stops on the price list really are.

You don't need to run this to use the API. The CSV is already in the repo.

The price list has no coordinates. It has a town, and an address like "I-44, EXIT 283 & US-69".
The middle of a town is typically 2 or 3 miles from its truck stops, which is enough to get the
detours wrong. So this looks for something better, best first:

  store  The chain's own store list has that number, or has only one store near that town. Or
         some brand's list has a business of that name in that very town, and only one.
  exit   OpenStreetMap knows where exit 283 on I-44 is.
  road   The place where the two highways in the address cross, or else the point on the one
         highway that is closest to the town.

A station that none of these find is left out, and load_data puts it in the middle of its town.
Where a list gave the position, its street address is kept in the last column.
At the end it says how far off each way is, measured on the stations with a known store number.

    uv run --with pyshp python scripts/locate_stations.py downloads

It keeps about 600 MB of downloads in that folder for the next run. Sources: All The Places
(CC0), OpenStreetMap through Overpass (ODbL) and the US Census Bureau's TIGER/Line (public domain).
Afterwards, scripts/audit_stations.py checks the result.
"""

import csv
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cache, lru_cache
from itertools import combinations
from operator import itemgetter
from pathlib import Path
from statistics import median

import numpy as np
import shapefile
from audit_stations import (
    BRANDS,
    DATA,
    EXIT,
    GENERIC,
    MILES_PER_DEGREE,
    can_share,
    highways_in,
    miles_between,
    normalise,
    on_listed_highway,
    price_list,
    region_at,
    towns,
    words,
)

DOWNLOADS = Path(sys.argv[1] if len(sys.argv) > 1 else "downloads")

# Today's store lists, and a year-old copy for the stores that have closed or changed hands since.
STORE_LISTS = "https://alltheplaces-data.openaddresses.io/runs"
RUNS = ("2026-12-12-13-32-53", "2025-12-06-13-33-06")
CHAINS = {  # what the price list calls them, and where All The Places keeps their stores
    r"\b(PILOT|FLYING J|ONE ?9)\b": ("pilot_flying_j",),
    r"\bLOVE'?S\b": ("loves_us",),
    # Not PETRO-CARD, PETRO SERVE USA and the other businesses that only start like Petro.
    r"^TA\b|^PETRO\b(?![ -]*(CARD|SERVE|MART|PLAZA|USA|CANADA))|TRAVELCENTERS OF AMERICA": (
        "travelcenters_of_america_us",
    ),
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

# Every list that has a street address for each place, to look businesses up by name.
NAMED_LISTS = tuple(
    """allsups_yesway_us alltown_fresh_us alltown_us ampm_us beacon_and_bridge_market_us bp
    bucees_us caseys_general_store_us cenex chevron_us circle_k cumberland_farms_us duck_thru_us
    ez_mart_us family_express_us fast_stop_us fastbreak_us fastrac_cafe_us good_2_go_stores_us
    hucks_us irving_oil kwik_fill_us kwik_trip loves_us mapco_us marathon_petroleum_us maverik
    mirabito_us murphy_usa_us phillips_66_conoco_76 pilot_flying_j quiktrip_us race_trac_us
    refuel_double_quick_us road_ranger_us roadys_us rocket_us royal_farms rutters_us
    seven_eleven_ca_us shell sheetz sinclair_us speedway_us speedy_stop_us stewarts_shops_us
    stinker_stores_us sunoco_us thorntons_us travelcenters_of_america_us
    united_dairy_farmers_us valero wawa weigels_us xtramart_us""".split()
)
# On these lists the reference is the number on the sign. On the rest it is only a database key.
NUMBERED_LISTS = {name for names in CHAINS.values() for name in names} | {"murphy_usa_us"}
# Words in too many names to pick one out, so the rest of the name has to be there as well.
COMMON = set("CORNER EASY EXPRESS FAST HIGHWAY MAIN PETRO QUICK QWIK ROUTE".split())
ROAD_WORDS = {"ROAD", "RD", "ST", "STREET", "AVE", "AVENUE", "HWY", "HIGHWAY", "PIKE"}
# These states gave their exits new numbers, and the price list may still use the old ones.
RENUMBERED = {"CT", "FL", "MA", "NY", "PA", "RI"}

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

Point = tuple[float, float]
Highway = tuple[str, int]  # ("I", 44), ("US", 69), or ("SR", 9) for anything smaller


@dataclass
class Station:
    id: int
    name: str
    address: str
    city: str
    state: str
    town: Point

    @property
    def highways(self) -> list[Highway]:
        return highways_in(self.address)


@dataclass
class Store:
    name: str
    brand: str
    number: int | None
    street: str
    city: str
    state: str | None
    at: Point


Found = tuple[Point, str]  # where, and the street address if a list gave one
known_places = cache(towns)


@dataclass
class Exit:
    letter: str
    highways: set[Highway]
    state: str
    at: Point
    old: bool  # that was its number once. Massachusetts got new ones in 2020 and 2021.


def main():
    places = towns()
    stations = [
        Station(
            id,
            s["name"],
            s["address"],
            s["city"],
            s["state"],
            places[normalise(s["city"]), s["state"]],
        )
        for id, s in price_list().items()
        if (normalise(s["city"]), s["state"]) in places
    ]
    stations.sort(key=lambda station: (station.state, station.id))  # one state's roads at a time
    ways = {
        "number": ("store", by_store_number),
        "named": ("store", by_name),
        "exit": ("exit", by_exit),
        "only": ("store", by_only_store),
        "road": ("road", by_highway),
    }
    found = {station.id: locate(station, ways) for station in stations}
    settle_shared_points(stations, ways, found)

    rows, how = [], Counter()
    for station in stations:
        way, at, street = found[station.id]
        how[way] += 1
        if at:
            lat, lng = round(at[0], 5), round(at[1], 5)
            rows.append((station.id, lat, lng, ways[way][0], street))
    with (DATA / "station_positions.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["opis_id", "lat", "lng", "located", "street"])
        writer.writerows(sorted(rows))
    print(f"{len(stations)} stations: {dict(how)}")

    known = [(station, hit[0]) for station in stations if (hit := by_store_number(station))]
    print(f"Miles from the store itself, on the {len(known)} stations with a known number:")
    ways["town"] = ("town", lambda station: (station.town, ""))
    for way, (_, find) in ways.items():
        if way != "number":
            off = [miles_between(at, hit[0]) for station, at in known if (hit := find(station))]
            near, far = sum(d <= 1 for d in off), sum(d > 5 for d in off)
            print(
                f"  {way:5} {len(off):5} compared, half are within {median(off):.2f}, "
                f"{near / len(off):.0%} within 1, {far / len(off):.1%} more than 5 off"
            )


def locate(station: Station, ways: dict, skip: int = 0) -> tuple[str, Point | None, str]:
    """The first way that finds it, leaving out the first `skip` ways."""
    for way, (_, find) in list(ways.items())[skip:]:
        if hit := find(station):
            return way, *hit
    return "town", None, ""


def settle_shared_points(stations: list[Station], ways: dict, found: dict) -> None:
    """Two stations can't both be one store. The one that was matched on less moves on."""
    order = list(ways)
    while True:
        shops = sorted(
            (s for s in stations if ways.get(found[s.id][0], ("",))[0] == "store"),
            key=lambda s: found[s.id][1],
        )
        losers = {}
        for i, one in enumerate(shops):
            for two in shops[i + 1 :]:
                if found[two.id][1][0] - found[one.id][1][0] > 0.001:
                    break
                apart = miles_between(found[one.id][1], found[two.id][1])
                if apart < 0.03 and not can_share(vars(one), vars(two)):
                    rank = {s.id: order.index(found[s.id][0]) for s in (one, two)}
                    for station in (one, two):
                        if rank[station.id] == max(rank.values()):
                            losers[station.id] = station
        if not losers:
            return
        for id, station in losers.items():
            found[id] = locate(station, ways, order.index(found[id][0]) + 1)


# --- The chains' own store lists --------------------------------------------------------------


def by_store_number(station: Station) -> Found | None:
    numbers = {int(number) for number in re.findall(r"#\s*(\d+)", station.name)}
    for store in stores_near(station, 40):
        if store.number in numbers and agrees(station, store):
            return store.at, store.street
    return None


def agrees(station: Station, store: Store) -> bool:
    """Chains reuse numbers between their brands, so the place has to fit as well."""
    return store.city == normalise(station.city) or close_to_town(station, store)


def close_to_town(station: Station, store: Store) -> bool:
    miles = miles_between(station.town, store.at)
    return miles <= 15 or (miles <= 25 and on_listed_highway(store.street, station.address))


def by_only_store(station: Station) -> Found | None:
    """The one store of that chain near that town, or the one on that highway."""
    near = stores_near(station, 8)
    # One company runs TA and Petro, and another 7-Eleven and Speedway.
    brand = station.name.split()[0]
    near = [store for store in near if store.name.upper().startswith(brand)] or near
    numbers = {str(number) for _, number in station.highways}
    on_it = [store for store in near if numbers & set(re.findall(r"\d+", store.street)[1:])]
    for choices in (near, on_it):
        if choices and all(miles_between(choices[0].at, store.at) < 0.3 for store in choices):
            return choices[0].at, choices[0].street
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
        for store in read_list(run, spider):
            lat, lng = store.at
            found.setdefault(store.number or (round(lat, 2), round(lng, 2)), store)
    return list(found.values())


def read_list(run: str, spider: str) -> list[Store]:
    """The US places on one list."""
    file = download(f"{STORE_LISTS}/{run}/output/{spider}.geojson", f"{run[:10]}/{spider}.json")
    found = []
    for feature in json.loads(file.read_text(encoding="utf-8") or "{}").get("features", []):
        about, where = feature["properties"], feature.get("geometry")
        if not where or about.get("addr:country") not in ("US", None):
            continue
        lng, lat = where["coordinates"][:2]
        name, ref = str(about.get("name") or ""), str(about.get("ref") or "")
        if spider == "allsups_yesway_us":
            ref = re.sub(r"^10(?=\d{4}$)", "", ref)  # store 2108 is "102108" on the older list
        # "TA Seymour #0065", "413", or else a reference like "382" or "45408_SHOP"
        number = (
            re.search(r"#\s*(\d+)", name)
            or re.fullmatch(r"(\d+)", name)
            or re.fullmatch(r"(\d+)(_\w+)?", ref)
        )
        # Some lists only have "600 Hwy 2 W, Devils Lake, ND 58301".
        full = [part.strip() for part in str(about.get("addr:full") or "").split(",")]
        city = str(about.get("addr:city") or (full[-2] if len(full) > 2 else ""))
        state = about.get("addr:state")
        street = about.get("addr:street_address") or (full[0] if len(full) > 2 else "")
        if not street and about.get("addr:street"):
            street = f"{about.get('addr:housenumber', '')} {about['addr:street']}"
        found.append(
            Store(
                name=name,
                brand=str(about.get("brand") or ""),
                number=int(number[1]) if number else None,
                street=clean_street(str(street), city, state),
                city=normalise(city),
                state=state,
                at=(lat, lng),
            )
        )
    return found


def clean_street(street: str, city: str, state: str | None) -> str:
    """One line with single spaces, and without the town and state that some put at the end."""
    street = " ".join(street.split()).strip(" ,")
    if city:
        town = r"[\s,]+".join(map(re.escape, city.split()))
        region = rf"([\s,]+{re.escape(state)}\b)?" if state else ""
        tail = rf",\s*{town}{region}(\s+\d{{5}}(-\d{{4}})?)?$"
        if state:
            tail += rf"|\s+{town}[\s,]+{re.escape(state)}(\s+\d{{5}}(-\d{{4}})?)?$"
        street = re.sub(tail, "", street, flags=re.IGNORECASE).strip(" ,")
    street = re.sub(r",?\s*\bP\.? ?O\.? ?Box\s+\d+", "", street, flags=re.IGNORECASE)
    return street if " " in street else ""  # "TBD" and "238TH" are not addresses


# --- Every list, by name ----------------------------------------------------------------------


def by_name(station: Station) -> Found | None:
    """The one business of that name in that town, whichever list it is on."""
    here = places_in_town().get((normalise(station.city), station.state), [])
    # A list can give the right town and the wrong point, so the point can't be far from it.
    hits = [
        store
        for store in here
        if miles_between(station.town, store.at) <= 25 and same_business(station, store)
    ]
    if not hits or any(miles_between(hits[0].at, store.at) >= 0.3 for store in hits):
        return None
    # A list point miles away from a listed exit right by the town is a slip in the list.
    at = hits[0].at
    exit = find_exit(station)
    if exit and miles_between(station.town, exit) <= 3 and miles_between(exit, at) > 5:
        return None
    return at, next((store.street for store in hits if store.street), "")


def singular(found: set[str]) -> set[str]:
    """So that "Corner Fuels" is "Corner Fuel"."""
    return {word[:-1] if len(word) > 3 and word.endswith("S") else word for word in found}


def numbers_in(name: str) -> set[int]:
    """The 304 of "BIG'S #304" or "BIGS 304", and the 663 of "MAJORS 663 TRUCK PLAZA"."""
    found = re.findall(r"#\s*(\d+)|\s(\d+)$|\b(\d{3,})\b", name)
    return {int(n) for groups in found for n in groups if n}


def same_business(station: Station, store: Store) -> bool:
    theirs = singular(words(f"{store.name} {store.brand}"))
    their_numbers = {int(n) for n in re.findall(r"\d+", store.name)}
    if store.number is not None:
        their_numbers.add(store.number)
    town = singular(words(station.city))
    chain = any(re.search(pattern, station.name) for pattern in CHAINS)
    for name in station.name.split(" / "):
        numbers = numbers_in(name)
        if numbers and their_numbers and not numbers & their_numbers:
            continue
        in_order = re.findall(r"[A-Z0-9]+", re.sub(r"[.'`’]", "", name))
        ours = singular({word for word in in_order if not word.isdigit()})
        if chain:
            # The chain's name says nothing. "TA EXPRESS WILLISTON" does, with the town in it.
            if town <= ours <= theirs:
                return True
            continue
        if numbers & their_numbers and (ours - singular(GENERIC)) & theirs:
            return True
        telling = ours - singular(GENERIC | BRANDS) - town - {station.state}
        needed = ours if telling <= COMMON else telling
        joined = "".join(word for word in in_order if not word.isdigit())  # "FASTMARKET"
        if telling and (needed <= theirs or joined in theirs):
            return True
    return False


@cache
def places_in_town() -> dict[tuple[str, str], list[Store]]:
    found = defaultdict(list)
    for spider in NAMED_LISTS:
        listed = read_list(RUNS[0], spider)
        unknown = [store for store in listed if not store.state]
        if unknown:
            for store, state in zip(unknown, region_at([s.at for s in unknown]), strict=True):
                store.state = state
        for store in listed:
            if spider not in NUMBERED_LISTS:
                store.number = None
            found[store.city, store.state.upper()].append(store)
    return found


# --- Highway exits ----------------------------------------------------------------------------


def by_exit(station: Station) -> Found | None:
    at = find_exit(station)
    if at is None:
        return None
    # A far exit is often another road's, or an old number. Unless a list has the business there,
    # the states that renumbered can't be believed. Elsewhere the exit stands, as truck stops can
    # be a long way out of town, unless something else in the row points at the town.
    far = miles_between(station.town, at) > 15 and not confirmed(station, at)
    if far and (station.state in RENUMBERED or points_elsewhere(station) or brand_in_town(station)):
        return None
    return at, ""


def find_exit(station: Station) -> Point | None:
    """The middle of the ramps of the exit in the address."""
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


def confirmed(station: Station, at: Point) -> bool:
    """Does some list have this chain or business, in this town, at that spot?"""
    numbers = {n for name in station.name.split(" / ") for n in numbers_in(name)}
    for store in stores_near(station, 40):
        if miles_between(at, store.at) < 1 and (not numbers or store.number in {None, *numbers}):
            return True
    ours = singular(words(station.name) - GENERIC) - singular(words(station.city))
    ours = {word for word in ours if not word.isdigit()}
    # Also run together, as one list writes "FASTMARKET" for FAST MARKET.
    ours |= {re.sub(r"[^A-Z]", "", name) for name in station.name.split(" / ")}
    return any(
        miles_between(at, store.at) < 1 and ours & singular(words(f"{store.name} {store.brand}"))
        for store in places_in_town().get((normalise(station.city), station.state), [])
    )


def points_elsewhere(station: Station) -> bool:
    """Does the row name a second road or a place, and is that by the town?"""
    if len(station.highways) > 1 and passes_town(station):
        return True
    place = named_place(station)
    return place is not None and any(
        len(dots) and from_point(place, dots).min() <= 1
        for dots in (highway_near(station, highway) for highway in station.highways)
    )


def passes_town(station: Station) -> bool:
    return any(len(highway_near(station, highway, within=3)) for highway in station.highways)


def brand_in_town(station: Station) -> bool:
    """A station named for its fuel brand, which a list has on a listed highway by the town."""
    brand = words(station.name) & BRANDS
    if not brand or words(station.name) - BRANDS - GENERIC:
        return False
    roads = [highway_near(station, highway, within=5) for highway in station.highways]
    return any(
        brand & words(f"{store.name} {store.brand}")
        and any(len(dots) and from_point(store.at, dots).min() < 0.3 for dots in roads)
        for store in places_in_town().get((normalise(station.city), station.state), [])
    )


def named_place(station: Station) -> Point | None:
    """The place near town that the name starts with, as "Sealston Deli" in King George does."""
    if any(re.search(pattern, station.name) for pattern in CHAINS):
        return None
    found = re.findall(r"[A-Z0-9]+", re.sub(r"[.'`’]", "", station.name.split(" / ")[0]))
    if not found or found[0] in BRANDS | GENERIC:
        return None
    for count in (3, 2, 1):
        name, rest = " ".join(found[:count]), found[count:]
        at = known_places().get((normalise(name), station.state))
        # "Mishawaka Road" is a road to Mishawaka, not a business in it.
        if at and rest and rest[0] not in ROAD_WORDS:
            return at if 0 < miles_between(station.town, at) <= 10 else None
    return None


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


def by_highway(station: Station) -> Found | None:
    lines = [dots for highway in station.highways if len(dots := highway_near(station, highway))]
    crossings = [found for one, two in combinations(lines, 2) if len(found := crossing(one, two))]
    # A name that starts with a place next to one of the roads says where on it.
    if place := named_place(station):
        for dots in crossings + lines:
            miles = from_point(place, dots)
            if miles.min() <= 1:
                return tuple(dots[miles.argmin()].tolist()), ""
    for dots in crossings + lines:
        miles = from_point(station.town, dots)
        if miles.min() <= 8:
            return tuple(dots[miles.argmin()].tolist()), ""
    return None


def crossing(one: np.ndarray, two: np.ndarray, within: float = 0.08) -> np.ndarray:
    """The points of `one` where `two` is right there."""
    scale = np.array([MILES_PER_DEGREE, MILES_PER_DEGREE * np.cos(np.radians(one[0, 0]))])
    near = np.zeros(len(one), bool)
    for part in np.array_split(two, len(two) // 500 + 1):
        gap = (one[:, None] - part) * scale
        near |= ((gap**2).sum(axis=2) < within**2).any(axis=1)
    return one[near]


def from_point(at: Point, dots: np.ndarray) -> np.ndarray:
    north, east = (dots - at).T * MILES_PER_DEGREE
    return np.hypot(north, east * np.cos(np.radians(at[0])))


def highway_near(station: Station, highway: Highway, within: float = 12) -> np.ndarray:
    """Points every 0.1 mile or less along that highway, around the town."""
    kind, number = highway
    # People write SR-285 for US 285 and the other way round, so take either if need be.
    for name in (kind, *{"US": ("SR",), "SR": ("US",)}.get(kind, ())):
        lines = highways(station.state).get((name, number), [])
        close = [line[from_point(station.town, line) <= within] for line in lines]
        if dots := [line for line in close if len(line)]:
            return np.concatenate(dots)
    return np.empty((0, 2))


@lru_cache(maxsize=2)  # a big state's roads are a lot of memory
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
