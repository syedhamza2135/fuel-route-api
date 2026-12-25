"""Rebuild data/us_places.csv, the offline list of US towns and their coordinates.

You don't need to run this to use the API. The CSV is already in the repo.

It joins two free lists, because each one is wrong in places:
- US-Cities-Database (MIT) follows post offices, so it finds small truck stop towns,
  but it puts Orlando on the coast.
- GeoNames, through the geonamescache package (CC BY 4.0), has good city centres,
  but its "Midway, FL" is a different Midway from the one with the truck stop.

They often spell a town differently, like "Mc Allen" and "McAllen". normalise() makes those one.

    pip install geonamescache
    git clone https://github.com/kelvins/US-Cities-Database
    python scripts/build_us_places.py US-Cities-Database/csv/us_cities.csv
"""

import csv
import sys
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

import geonamescache

sys.path.append(str(Path(__file__).resolve().parent.parent))
from planner.names import STATES, normalise

OUT = Path(__file__).resolve().parent.parent / "data" / "us_places.csv"

# Truck stop towns that are missing from both lists ("zipcodes" package), and six that sat
# 9 to 21 miles from the real town (Wikipedia).
CORRECTIONS = [
    ("Brookpark", "OH", 41.4025, -81.8338),
    ("Elizabethport", "NJ", 40.6534, -74.1869),
    ("Henrico", "VA", 37.5497, -77.3164),
    ("Atwood", "CO", 40.55056, -103.27472),
    ("Jean", "NV", 35.78, -115.33),
    ("Lenorah", "TX", 32.27167, -101.87611),
    ("Mc Dermitt", "NV", 41.99028, -117.72083),
    ("San Simon", "AZ", 32.26806, -109.23028),
    ("Snowville", "UT", 41.97278, -112.71639),
]


def miles(a, b):
    lat1, lng1, lat2, lng2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * 3958.8 * asin(sqrt(h))


def main(us_cities_csv):
    geonames = {}
    cities = geonamescache.GeonamesCache(min_city_population=500).get_cities().values()
    for c in sorted(cities, key=lambda c: -c["population"]):
        if c["countrycode"] == "US" and c["admin1code"] in STATES:
            key = (normalise(c["name"]), c["admin1code"])
            geonames.setdefault(key, (c["name"], c["latitude"], c["longitude"], c["population"]))
    people = {key: town[3] for key, town in geonames.items()}
    # GeoNames only has the long name. The short one is in the other list.
    people["NEWYORK", "NY"] = people["NEWYORKCITY", "NY"]
    del geonames["NEWYORKCITY", "NY"]

    places = {}
    with Path(us_cities_csv).open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["STATE_CODE"] in STATES:  # leaves out Puerto Rico, which has no road here
                place = (row["CITY"], float(row["LATITUDE"]), float(row["LONGITUDE"]))
                places.setdefault((normalise(row["CITY"]), row["STATE_CODE"]), place)

    for key, (name, lat, lng, population) in geonames.items():
        if key in places:
            gap = miles(places[key][1:], (lat, lng))
            same_town = gap <= 30 or (gap <= 60 and population >= 20_000)
            if not same_town:
                continue  # two towns share a name, so trust the post office
        places[key] = (name, lat, lng)

    for name, state, lat, lng in CORRECTIONS:
        places[normalise(name), state] = (name, lat, lng)

    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["city", "state", "lat", "lng", "population"])
        for key in sorted(places, key=lambda key: (key[1], key[0])):
            name, lat, lng = places[key]
            writer.writerow([name, key[1], round(lat, 5), round(lng, 5), people.get(key, "")])
    print(f"Wrote {len(places)} places to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
