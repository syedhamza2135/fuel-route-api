import pytest

from planner.names import normalise, split_state
from planner.places import find_place, suggest
from planner.problems import TripProblem

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("typed", "name"),
    [
        ("Dallas, TX", "Dallas, TX"),
        ("dallas tx", "Dallas, TX"),
        ("Dallas, Texas, USA", "Dallas, TX"),
        ("Dallas, TX 75201", "Dallas, TX"),
        ("New York", "New York, NY"),
        ("Washington, D.C.", "Washington, DC"),
        ("saint louis, mo", "St. Louis, MO"),
        ("Winston Salem, NC", "Winston-Salem, NC"),
        ("80202", "Denver, CO 80202"),
        ("80202-1234", "Denver, CO 80202"),
        ("41.8781,-87.6298", "41.8781, -87.6298 (near Chicago Loop, IL)"),
    ],
)
def test_understands(typed, name):
    """All of these are looked up in our own data."""
    assert find_place(typed).name == name


@pytest.mark.parametrize(
    ("typed", "code", "words"),
    [
        ("Springfield", "ambiguous_place", "Add the state"),
        ("Texas", "ambiguous_place", "is a state"),
        ("Dalas, TX", "place_not_found", "no Dalas in Texas"),
        ("00000", "place_not_found", "no ZIP code"),
    ],
)
def test_says_what_to_do_instead_of_guessing(typed, code, words):
    with pytest.raises(TripProblem) as caught:
        find_place(typed)
    assert caught.value.code == code
    assert words in caught.value.detail


def test_offers_the_towns_that_a_typo_could_mean():
    with pytest.raises(TripProblem) as caught:
        find_place("Dalas, TX")
    assert "Dallas, TX" in caught.value.extra["suggestions"]


PHOTON, NOMINATIM = "photon.komoot.io", "nominatim.openstreetmap.org"
WHITE_HOUSE = {
    "features": [
        {
            "properties": {
                "countrycode": "US",
                "name": "White House",
                "housenumber": "1600",
                "street": "Pennsylvania Avenue Northwest",
                "city": "Washington",
                "state": "District of Columbia",
            },
            "geometry": {"coordinates": [-77.0365, 38.8977]},
        }
    ]
}


def test_asks_for_a_street_address_once(internet):
    internet.will_say(PHOTON, WHITE_HOUSE)
    address = "1600 Pennsylvania Avenue NW, Washington, DC"
    spot = find_place(address)
    assert spot.name.startswith("White House, 1600 Pennsylvania Avenue")
    assert (spot.lat, spot.lng) == (38.8977, -77.0365)
    assert find_place(address) == spot
    assert len(internet.asked) == 1


def test_asks_someone_else_when_the_address_lookup_is_down(internet):
    internet.will_say(PHOTON, None)
    internet.will_say(
        NOMINATIM,
        [{"display_name": "Graceland, Memphis, United States", "lat": "35.046", "lon": "-90.023"}],
    )
    assert find_place("Graceland, Elvis Presley Boulevard").name == "Graceland, Memphis"


def test_no_such_address_is_not_the_same_as_no_answer(internet):
    internet.will_say(PHOTON, {"features": []}, None)
    internet.will_say(NOMINATIM, None)
    with pytest.raises(TripProblem) as caught:
        find_place("12 Nowhere Lane")
    assert caught.value.code == "place_not_found"
    with pytest.raises(TripProblem) as caught:
        find_place("13 Nowhere Lane")
    assert (caught.value.code, caught.value.status) == ("address_lookup_unavailable", 503)


def test_suggests_the_biggest_towns_first():
    assert [town.name for town in suggest("san")][:2] == ["San Antonio, TX", "San Diego, CA"]
    assert next(town.name for town in suggest("portland, m")) == "Portland, ME"
    assert suggest("") == suggest("  ") == []
    assert suggest("%") == []


def test_names():
    assert normalise("Ft. Wayne") == normalise("FORT WAYNE")
    assert normalise("O'Fallon") == normalise("O’Fallon") == "OFALLON"
    assert split_state("Kansas City, Missouri") == ("Kansas City", "MO")
    assert split_state("Kansas") == ("Kansas", None)
