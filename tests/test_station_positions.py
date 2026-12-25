"""The committed station positions hold up, checked without the downloads or a database."""

import sys
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parent.parent / "scripts"))

from audit_stations import DATA, KNOWN_FAR, audit, miles_between, read_csv

ROWS = read_csv(DATA / "station_positions.csv")
BY_ID = {int(row["opis_id"]): row for row in ROWS}


def at(id: int) -> tuple[float, float]:
    return float(BY_ID[id]["lat"]), float(BY_ID[id]["lng"])


def test_the_audit_finds_nothing_wrong():
    problems, far = audit(ROWS)
    assert problems == []
    # A reason for a station that is no longer far is out of date.
    assert set(KNOWN_FAR) <= {int(line.split()[0]) for line in far}


@pytest.mark.parametrize(
    ("id", "place", "street"),
    [
        (68321, (29.061, -99.003), "13489 Interstate 35 S"),  # Big's #304, Moore TX
        (6058, (40.652, -84.581), "10391 US 127 N"),  # Motor Inn, Mendon OH
        (70419, (27.613, -99.524), "13602 MINES RD"),  # Fuel America, Laredo TX
        (3539, (29.602, -97.952), "2999 N. Hwy 123 Bypass"),  # Bigs 211, Seguin TX
    ],
)
def test_stations_are_found_by_their_name(id, place, street):
    assert BY_ID[id]["located"] == "store"
    assert BY_ID[id]["street"] == street
    assert miles_between(at(id), place) < 0.3


def test_a_reused_store_number_does_not_move_big_lake_to_ozona():
    assert miles_between(at(70503), (31.191, -101.467)) < 3


def test_an_old_exit_number_does_not_move_salisbury_to_wakefield():
    assert miles_between(at(68036), (42.842, -70.861)) < 5


@pytest.mark.parametrize(
    ("other", "petro"),
    [(62753, 52477), (72630, 9423)],  # PETRO SERVE USA in West Fargo, PETRO-CARD in Fulton
)
def test_businesses_that_only_start_like_petro_are_not_on_a_petro(other, petro):
    assert other not in BY_ID or miles_between(at(other), at(petro)) > 0.3


@pytest.mark.parametrize(
    ("id", "place"),
    [
        (70509, (31.742, -98.948)),  # Allsup's #2108, Early TX
        (71350, (32.326, -102.549)),  # Allsup's #2206, Andrews TX
    ],
)
def test_allsups_numbers_are_read_from_the_older_list(id, place):
    assert miles_between(at(id), place) < 0.3


def test_a_place_in_the_name_says_where_on_the_road():
    assert miles_between(at(70964), (38.261, -77.332)) < 1  # Sealston Deli


def test_a_far_exit_stands_when_the_address_names_nothing_else():
    assert BY_ID[4700]["located"] == "exit"  # A C Truckstop, I-80 exit 290 outside Laramie


def test_streets_are_one_clean_line():
    for row in ROWS:
        assert row["street"] == " ".join(row["street"].split()), row["opis_id"]
        assert not row["street"] or row["located"] == "store", row["opis_id"]
        assert not row["street"] or " " in row["street"], row["opis_id"]  # not "TBD"
        assert "PO BOX" not in row["street"].upper(), row["opis_id"]
