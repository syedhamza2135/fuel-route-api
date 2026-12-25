import pytest

from planner.models import Town, ZipCode
from planner.names import normalise, split_state
from planner.places import find_place, nearest_town, suggest
from planner.problems import TripProblem

from .conftest import NOMINATIM, PHOTON

pytestmark = pytest.mark.django_db

READ_AS = {
    "Dallas, TX": "Dallas, TX",
    "dallas tx": "Dallas, TX",
    "  DALLAS ,TX ": "Dallas, TX",
    "Dallas, Texas, USA": "Dallas, TX",
    "Dallas, TX, United States of America": "Dallas, TX",
    "New York": "New York, NY",
    "New York New York": "New York, NY",
    "Washington, D.C.": "Washington, DC",
    "Washington, District of Columbia": "Washington, DC",
    "Kansas City MO": "Kansas City, MO",
    "Charleston West Virginia": "Charleston, WV",
    # What people really write
    "NYC": "New York, NY",
    "N.Y.C.": "New York, NY",
    "LA": "Los Angeles, CA",
    "L.A.": "Los Angeles, CA",
    "SF": "San Francisco, CA",
    "Philly": "Philadelphia, PA",
    "Vegas": "Las Vegas, NV",
    "NYC, NY": "New York, NY",
    "Chicago, Ill.": "Chicago, IL",
    "Boston, Mass.": "Boston, MA",
    "Los Angeles, Calif.": "Los Angeles, CA",
    # One town, many spellings
    "saint louis, mo": "St. Louis, MO",
    "St.Louis, MO": "St. Louis, MO",
    "E. St. Louis, IL": "East Saint Louis, IL",
    "Port St. Lucie, FL": "Port Saint Lucie, FL",
    "N Little Rock, AR": "North Little Rock, AR",
    "Winston Salem, NC": "Winston-Salem, NC",
    "Mc Allen, TX": "McAllen, TX",
    "De Kalb, IL": "DeKalb, IL",
    "Lasalle, IL": "La Salle, IL",
    "Espanola, NM": "Española, NM",
    "Coeur d’Alene ID": "Coeur d'Alene, ID",
    "Dalles, OR": "The Dalles, OR",
    "Bronx, NY": "The Bronx, NY",
    # ZIP codes and points
    "80202": "Denver, CO 80202",
    "80202-1234": "Denver, CO 80202",
    "CO 80202": "Denver, CO 80202",
    "Dallas, TX 75201": "Dallas, TX 75201",
    "Dallas, TX, 75201": "Dallas, TX 75201",
    "Dallas, GA 75201": "Dallas, GA",
    "41.8781,-87.6298": "41.8781, -87.6298 (near Chicago Loop, IL)",
}


@pytest.mark.parametrize("typed", READ_AS)
def test_understands(typed):
    """All of these are looked up in our own data, without asking anyone."""
    assert find_place(typed).name == READ_AS[typed]


ASKS = {
    "Springfield": ("ambiguous_place", "27 towns called Springfield. Add the state."),
    "Texas": ("ambiguous_place", "Texas is a state. Add a town."),
    "TX": ("ambiguous_place", "Texas is a state. Add a town."),
    "West Virginia": ("ambiguous_place", "West Virginia is a state. Add a town."),
    "Dalas, TX": ("place_not_found", "There is no Dalas in Texas."),
    "00000": ("place_not_found", "There is no ZIP code 00000. Check it"),
    "Toronto, ON": ("outside_the_usa", "Toronto, ON is not in the USA."),
    "Tijuana, Mexico": ("outside_the_usa", "not in the USA"),
    "Honolulu": ("outside_the_usa", "Honolulu, HI is outside the lower 48 states."),
    "43.65,-79.38": ("outside_the_usa", "outside the lower 48 states"),
    "-96.8,32.78": ("outside_the_usa", "Write the latitude first."),
    # Asked online, where the best guess is wrong
    "Paris, France": ("place_not_found", "was not found in the USA"),
    "Dalas": ("place_not_found", "was not found in the USA"),
    "asdfghjkl": ("place_not_found", "was not found in the USA"),
    "12 Nowhere Lane, Dallas, TX": ("place_not_found", "was not found in the USA"),
    "4001 W 7th St, Fort Worth, TX 76107": ("place_not_found", "was not found in the USA"),
    "Walmart Distribution Center": ("ambiguous_place", "more than one"),
    "Empire State Building": ("ambiguous_place", "Add the town and state."),
}


@pytest.mark.parametrize("typed", ASKS)
def test_asks_instead_of_guessing(internet, typed):
    internet.knows_addresses()
    code, words = ASKS[typed]
    with pytest.raises(TripProblem) as caught:
        find_place(typed)
    assert caught.value.code == code
    assert words in caught.value.detail


@pytest.mark.parametrize(
    ("typed", "suggestion"),
    [
        ("Springfield", "Springfield, MO"),
        ("Dalas, TX", "Dallas, TX"),
        ("Dalas", "Dallas, Texas"),
        ("-96.8,32.78", "32.78, -96.8"),
    ],
)
def test_every_suggestion_can_be_used_as_it_is(internet, typed, suggestion):
    internet.knows_addresses()
    with pytest.raises(TripProblem) as caught:
        find_place(typed)
    assert suggestion in caught.value.extra["suggestions"]
    assert find_place(suggestion).matched in ("town", "point")


@pytest.mark.parametrize(
    ("typed", "name"),
    [
        ("1600 Pennsylvania Ave NW, Washington, DC", "White House, 1600 Pennsylvania Avenue"),
        ("1701 Wynkoop St, Denver", "Union Station, 1701 Wynkoop Street, Denver, Colorado"),
        ("Mall of America, MN", "Mall of America, 60 East Broadway, Bloomington, Minnesota"),
        ("O'Hare Airport", "O'Hare International Airport"),
        ("Disneyland", "Disneyland, 1313 South Harbor Boulevard, Anaheim, California"),
    ],
)
def test_finds_addresses_and_says_what_it_made_of_them(internet, typed, name):
    internet.knows_addresses()
    place = find_place(typed)
    assert place.name.startswith(name)
    assert place.matched == "address"
    assert place.notes == (f"“{typed}” was read as {place.name}.",)
    assert find_place(typed) == place
    assert len(internet.asked) == 1, "the second time it knows"


def test_every_town_and_zip_code_can_be_used():
    """Border and beach towns too. Only Alaska and Hawaii are left out."""
    towns = list(Town.objects.exclude(state__in=("AK", "HI")).order_by("?")[:400])
    zips = list(ZipCode.objects.exclude(state__in=("AK", "HI")).order_by("?")[:200])
    for typed in ("International Falls, MN", "Sumas, WA", "79901", "Key West, FL", "Calais, ME"):
        assert find_place(typed)
    for town in towns:
        found = find_place(town.name)
        assert (found.name, found.lat, found.lng) == (town.name, town.lat, town.lng)
    for zip_code in zips:
        assert find_place(zip_code.code).name == zip_code.name


def test_asks_someone_else_when_the_address_lookup_is_down(internet):
    internet.will_say(PHOTON, None)
    internet.will_say(
        NOMINATIM,
        [
            {
                "display_name": "Graceland, 3764, Elvis Presley Boulevard, Memphis, Shelby County, "
                "Tennessee, 38116, United States",
                "lat": "35.046",
                "lon": "-90.023",
            }
        ],
    )
    assert find_place("Graceland, Memphis TN").name.startswith("Graceland, 3764, Elvis Presley")


def test_no_such_address_is_not_the_same_as_no_answer(internet):
    internet.will_say(PHOTON, {"features": []}, None)
    internet.will_say(NOMINATIM, None)
    with pytest.raises(TripProblem) as caught:
        find_place("12 Nowhere Lane")
    assert caught.value.code == "place_not_found"
    with pytest.raises(TripProblem) as caught:
        find_place("13 Nowhere Lane")
    assert (caught.value.code, caught.value.status) == ("address_lookup_unavailable", 503)


@pytest.mark.parametrize(
    ("typed", "first"),
    [
        ("san", ["San Antonio, TX", "San Diego, CA"]),
        ("dallas tx", ["Dallas, TX"]),
        ("houston te", ["Houston, TX"]),
        ("portland, m", ["Portland, ME"]),
        ("portland,", ["Portland, OR"]),
        ("st. l", ["St. Louis, MO"]),
        ("St.", ["Saint Paul, MN", "St. Louis, MO"]),
        ("mcal", ["McAllen, TX"]),
        ("nyc", ["New York, NY"]),
        ("la", ["Los Angeles, CA"]),
    ],
)
def test_suggests_the_biggest_towns_first(typed, first):
    assert [town.name for town in suggest(typed)][: len(first)] == first


def test_has_nothing_to_suggest_for_nothing():
    for typed in ("", "  ", "%", ",", "zzzz", ", tx"):
        assert suggest(typed) == []


def test_the_nearest_town_can_be_kept_inside_a_state():
    kansas_city = (39.0997, -94.5786)
    assert nearest_town(*kansas_city).state == "MO"
    assert nearest_town(*kansas_city, state="KS").state == "KS"
    assert nearest_town(35.0, -70.0) is None  # the Atlantic


def test_names():
    assert normalise("Ft. Wayne") == normalise("FORT WAYNE")
    assert normalise("O'Fallon") == normalise("O’Fallon") == "OFALLON"
    assert split_state("Kansas City, Missouri") == ("Kansas City", "MO")
    assert split_state("Kansas") == ("Kansas", None)
    assert split_state("West Virginia") == ("West Virginia", None)
