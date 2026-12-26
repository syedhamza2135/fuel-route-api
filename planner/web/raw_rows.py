"""A few rows of the price list as they came, what is wrong with them, and what I did about it.

A test looks for every row in the list and counts every number again.
"""

from typing import NamedTuple

from .story import CODE


class Row(NamedTuple):
    line: int  # in data/fuel-prices.csv
    before: str
    problem: str  # this part gets the marker
    after: str


class Finding(NamedTuple):
    rows: list[Row]
    done: str
    words: str


FINDINGS = [
    Finding(
        [Row(4645, "68368,AKAL TRAVEL CENTER,", "I-80 EX 360", ",Waco,NE,413,2.799")],
        "Found at its exit",
        "OpenStreetMap knows where exit 360 is. 1,661 stations were found this way. This one has "
        "the cheapest fuel between New York and Los Angeles.",
    ),
    Finding(
        [Row(7578, "72445,", "SHEETZ #639", ",I-80 Exit 223,Youngstown,OH,573,3.059")],
        "Found by its number",
        "Sheetz publishes where its stores are. So do Pilot, Love’s and other chains, and that "
        "placed half of the stations.",
    ),
    Finding(
        [
            Row(line, '65092,BP,"I-94 & US-12, EXIT 210",Dearborn,MI,325,', price, "")
            for line, price in ((2801, "3.579"), (2802, "3.759"), (2803, "4.099"), (2804, "3.199"))
        ],
        "Averaged",
        "One station, four prices, and nothing says which is the latest. It gets the average, "
        "$3.659. 487 stations have more than one price.",
    ),
    Finding(
        [Row(16, "79,DELAWARE TRUCK PLAZA,US-13 & US-40,New Castle", " " * 30, ",DE,243,3.249")],
        "Trimmed",
        "30 blanks after the name of the town. 1,256 rows have them.",
    ),
    Finding(
        [
            Row(
                1624,
                '52493,10 ACRE TRUCKSTOP,"HWY-401, EXIT 53B & HWY 1",Belleville,',
                "ON",
                ",420,3.45750874",
            )
        ],
        "Left out",
        "ON is Ontario, and these trips stay in the USA. 620 rows are from Canada.",
    ),
]


def raw_list() -> dict:
    return {
        "findings": FINDINGS,
        "all": CODE + "data/fuel-prices.csv",
        "script": CODE + "scripts/locate_stations.py",
    }
