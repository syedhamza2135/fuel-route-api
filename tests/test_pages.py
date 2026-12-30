"""The pages as a browser gets them, before any script has run."""

import csv
import json
import re
from collections import Counter, defaultdict
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import django
import numpy as np
import pytest
from django.conf import settings
from django.template.defaultfilters import floatformat

from planner.names import STATES
from planner.stations import price_list
from planner.trip import TripRequest, plan_trip
from planner.web.atlas import drawing, project
from planner.web.headline import cheapest
from planner.web.profile import profile
from planner.web.raw_rows import FINDINGS
from planner.web.story import CHAPTERS, CODE, README
from planner.web.views import EXAMPLES

pytestmark = pytest.mark.django_db

DALLAS_HOUSTON = {"start": "Dallas, TX", "finish": "Houston, TX"}
NEW_YORK_LOS_ANGELES = dict(zip(("start", "finish"), EXAMPLES[0], strict=True))
CALIFORNIA = {"start": "San Francisco, CA", "finish": "Los Angeles, CA"}


class Page(HTMLParser):
    """Every element with the words inside it. A tag that is never closed is an error."""

    NO_END = {"meta", "link", "input", "br", "img"}

    def __init__(self, response):
        super().__init__()
        self.response, self.open, self.elements = response, [], []
        self.feed(response.content.decode())
        self.close()
        assert self.open == []

    def handle_starttag(self, tag, attrs):
        element = {"tag": tag, "text": "", **dict(attrs)}
        self.elements.append(element)
        if tag not in self.NO_END:
            self.open.append(element)

    def handle_data(self, text):
        if self.open and self.open[-1]["tag"] != "script":
            for element in self.open:
                element["text"] += text

    def handle_endtag(self, tag):
        if tag not in self.NO_END:
            element = self.open.pop()
            assert element["tag"] == tag
            element["last"] = len(self.elements)

    def all(self, tag="", kind="") -> list[dict]:
        """Elements by their tag, by a class, or by both."""
        return [
            element
            for element in self.elements
            if tag in ("", element["tag"])
            and (not kind or kind in element.get("class", "").split())
        ]

    def words(self, tag="html", kind="") -> str:
        """What it says, with the spaces and line breaks of the template taken out."""
        return " ".join(self.all(tag, kind)[0]["text"].split())

    def links(self, kind) -> dict[str, str]:
        """The links in the first box of that class."""
        box = self.all(kind=kind)[0]
        inside = self.elements[self.elements.index(box) : box["last"]]
        return {a["text"].strip(): a["href"] for a in inside if a["tag"] == "a"}


@pytest.fixture
def visit(client):
    return lambda url="/", **query: Page(client.get(url, query))


# --- A trip -----------------------------------------------------------------------------------


def test_opens_on_an_example_without_asking_anyone(visit, internet):
    page = visit()
    assert page.response.status_code == 200
    assert page.words("h1") == "Buy the dip. It’s in Nebraska."
    assert [box["value"] for box in page.all("input")[:2]] == ["New York, NY", "Los Angeles, CA"]
    assert "s-maxage" in page.response["Cache-Control"], "a CDN can keep it"
    assert internet.asked == []


@pytest.mark.parametrize("asked", [DALLAS_HOUSTON, NEW_YORK_LOS_ANGELES], ids=["short", "long"])
def test_the_page_says_the_same_as_the_api(visit, client, asked):
    page, answer = visit(**asked), client.get("/api/v1/trip", asked).json()
    cost, stops = f"${answer['total_fuel_cost']:,.2f}", answer["stops"]
    assert page.words("p", "dollars") == cost
    assert cost in page.words("title")
    total = page.words("div", "total")
    assert f"${answer['saved']:,.0f} less" in total
    assert f"{answer['distance_miles']:,.0f} miles, in {len(stops)} stop" in total

    rows = page.all("li", "stop")
    for row, stop in zip(rows, stops, strict=True):
        says = " ".join(row["text"].split())
        assert says.startswith(f"${stop['price']:.3f} {stop['city']}, {stop['state']}, mile ")
        assert _miles("mile", says) == pytest.approx(stop["mile"], abs=0.55)  # rounded twice
        assert stop["why"] in says
        assert f"{floatformat(stop['gallons'], 1)} gallons at {stop['name']}" in says
        assert f"cost ${stop['cost']:.2f}." in says


@pytest.mark.parametrize("asked", [DALLAS_HOUSTON, NEW_YORK_LOS_ANGELES], ids=["short", "long"])
def test_the_answer_on_the_page_is_what_the_api_says(visit, client, asked):
    (example,) = [box for box in visit(**asked).all("pre") if "data-answer" in box]
    request, _, shown = example["text"].partition("\n")
    answer = client.get(request.removeprefix("GET ")).json()
    there = {**answer, **min(answer["stops"], key=lambda stop: stop["price"])}
    lines = re.findall(r'^ *("\w+": .*?),?$', shown, re.M)
    fields = json.loads("{" + ",".join(line for line in lines if not line.endswith("[")) + "}")
    assert {"distance_miles", "total_fuel_cost", "price", "why"} <= fields.keys()
    assert fields == {name: there[name] for name in fields}


def _miles(word: str, text: str) -> int:
    return int(re.search(rf"\b{word} ([\d,]+)", text)[1].replace(",", ""))


def test_the_list_to_copy_has_all_that_a_driver_needs(visit, client):
    text = visit(**NEW_YORK_LOS_ANGELES).words("pre", "sheet-to-copy")
    answer = client.get("/api/v1/trip", NEW_YORK_LOS_ANGELES).json()
    for stop in answer["stops"]:
        entry = text[text.index(f"{stop['number']}. {stop['city']}, {stop['state']}, mile ") :]
        assert _miles("mile", entry) == pytest.approx(stop["mile"], abs=0.55)
        assert f"{stop['name']}, {stop['address']}" in text
        gallons = floatformat(stop["gallons"], 1)
        assert f"{gallons} gallons at ${stop['price']:.3f} = ${stop['cost']:.2f}" in text
    assert "Starts with 25 gallons and arrives with 25 gallons" in text
    assert "This plan: http://testserver/?start=New+York%2C+NY&finish=Los+Angeles%2C+CA" in text


@pytest.mark.parametrize("stop_cost", [10, 0], ids=["recommended", "cheapest"])
def test_every_option_is_a_link_to_that_plan(visit, stop_cost):
    page = visit(**NEW_YORK_LOS_ANGELES, stop_cost=stop_cost)
    options, cost = page.links("how-many"), _dollars(page.words("p", "dollars"))
    assert len(options) >= 5
    for says, url in options.items():
        stops, sign, dollars = re.fullmatch(r"(\d+) stops? ([+\u2212]?)(\$[\d.]+)", says).groups()
        there = visit(url)
        assert len(there.all("li", "stop")) == int(stops)
        more = {"": 0, "+": _dollars(dollars), "\N{MINUS SIGN}": -_dollars(dollars)}[sign]
        assert _dollars(there.words("p", "dollars")) == pytest.approx(cost + more)


def _dollars(text: str) -> float:
    return float(text.strip("$").replace(",", ""))


def test_the_examples_are_other_trips(visit):
    assert list(visit(**DALLAS_HOUSTON).links("examples")) == [
        "New York to Los Angeles",
        "Chicago to Denver",
        "Detroit to Buffalo",
        "Seattle to Miami",
    ]


@pytest.mark.parametrize(("ends", "stop_cost"), [(EXAMPLES[0], 10), (EXAMPLES[-1], 0)])
def test_the_way_in_google_maps_goes_by_the_first_nine_stops(visit, client, ends, stop_cost):
    asked = {"start": ends[0], "finish": ends[1], "stop_cost": stop_cost}
    (link,) = [a for a in visit(**asked).all("a") if "google" in a["href"]]
    asks = parse_qs(urlsplit(link["href"]).query)
    trip = client.get("/api/v1/trip", asked).json()

    def at(place):
        return f"{place['lat']:.5f},{place['lng']:.5f}"

    assert (asks["origin"], asks["destination"]) == ([at(trip["start"])], [at(trip["finish"])])
    assert asks["waypoints"][0].split("|") == [at(stop) for stop in trip["stops"][:9]]


def test_the_drive_goes_by_the_same_numbers(visit, client):
    page = visit(**NEW_YORK_LOS_ANGELES)
    script = re.search(r'<script id="trip-data"[^>]*>(.*?)</script>', _html(page))[1]
    drive, trip = json.loads(script), client.get("/api/v1/trip", NEW_YORK_LOS_ANGELES).json()
    for there, stop in zip(drive["stops"], trip["stops"], strict=True):
        assert there["at"] == [stop["lng"], stop["lat"]]
        same = ("number", "name", "price", "gallons", "cost")
        assert [there[key] for key in same] == [stop[key] for key in same]
        assert there["town"] == f"{stop['city']}, {stop['state']}"
        assert (there["mile"], there["before"], there["after"]) == pytest.approx(
            (stop["mile"], stop["tank_before"], stop["tank_after"]), abs=0.051
        )
    assert (drive["gallons"], drive["tank"], drive["mpg"], drive["reserve"]) == (25, 50, 10, 25)
    assert trip["stops"][drive["dip"]]["price"] == min(stop["price"] for stop in trip["stops"])


def test_a_trip_without_a_stop(visit):
    page = visit(**DALLAS_HOUSTON, start_gallons=50)
    assert page.words("h1") == "Keep driving. The tank covers it."
    assert page.words("p", "dollars") == "$0"
    assert "The fuel in the tank covers all 240 miles" in page.words("div", "total")
    assert page.words("div", "list").endswith("Arrive in Houston, TX with 26 gallons.")
    assert not page.all("li", "stop")
    assert not page.all(kind="options")
    assert not page.all(kind="sheet-to-copy")


def test_a_trip_where_the_price_list_has_no_stations(visit, internet):
    internet.has_roads("san_francisco_los_angeles")
    page = visit(**CALIFORNIA)
    assert page.words("h1") == "No dip here. The price list skips this road."
    assert page.words("p", "dollars").startswith("about $")
    assert page.words("p", "no-prices") == "No prices listed"
    for tag, kind in (("a", "post"), ("i", "dot"), ("li", "stop")):
        (sign,) = page.all(tag, kind)
        assert "guess" in sign["class"]
        assert "dip" not in sign["class"].split()
    assert "gallons at about $" in page.words("pre", "sheet-to-copy")
    assert "is an estimate" in page.words("pre", "sheet-to-copy")


@pytest.mark.parametrize(
    ("asked", "town"),
    [
        (NEW_YORK_LOS_ANGELES, "Nebraska"),
        (DALLAS_HOUSTON, "Wilmer, TX"),
        ({"start": "Detroit, MI", "finish": "Buffalo, NY"}, "Ohio"),
    ],
)
def test_the_headline_names_the_place_with_the_cheapest_stop(visit, asked, town):
    """Far away, a state says more than a small town. Close by, it's the other way around."""
    page = visit(**asked)
    assert page.words("h1") == f"Buy the dip. It’s in {town}."
    prices = [_dollars(" ".join(sign["text"].split())) for sign in page.all("b", "board")]
    (dip,) = page.all("li", "dip")
    assert f"${min(prices):.3f}" in dip["text"]
    assert int(dip["data-stop"]) == prices.index(min(prices)) + 1


def test_empty_boxes_and_words_we_do_not_know_are_ignored(visit):
    page = visit(**DALLAS_HOUSTON, start_gallons="", stop_cost="", utm_source="somewhere")
    assert page.response.status_code == 200


# --- Problems ---------------------------------------------------------------------------------


def test_a_problem_is_explained_next_to_the_form(visit):
    page = visit(start="Springfield", finish="Houston, TX")
    assert page.response.status_code == 400
    assert "s-maxage" not in page.response.get("Cache-Control", "")
    assert page.words("h1") == "Which Springfield?"
    assert page.words("div", "problem").startswith("There are 27 towns called Springfield.")
    start, finish = page.all("input")[:2]
    assert (start["value"], finish["value"]) == ("Springfield", "Houston, TX")
    assert (start["aria-invalid"], start["aria-describedby"]) == ("true", "problem")
    assert "aria-invalid" not in finish


def test_one_click_on_a_suggestion_fixes_it(visit, internet):
    internet.has_roads("dallas_houston")  # any road will do here
    suggestions = visit(start="Dallsa, TX", finish="Houston, TX").links("problem")
    assert "Dallas, TX" in suggestions
    assert visit(suggestions["Dallas, TX"]).all("input")[0]["value"] == "Dallas, TX"


def test_a_wrong_number_opens_the_part_of_the_form_that_it_is_in(visit):
    page = visit(**DALLAS_HOUSTON, start_gallons="60")
    assert page.response.status_code == 400
    assert page.words("h1") == "Hold on. That won’t work."
    assert "50" in page.words("div", "problem")
    assert "open" in page.all("details", "more")[0]
    (wrong,) = [box for box in page.all("input") if "aria-invalid" in box]
    assert (wrong["name"], wrong["value"]) == ("start_gallons", "60")


def test_the_headline_says_what_kind_of_problem_it_is(visit, internet):
    internet.will_say("photon.komoot.io", {"features": []})
    internet.will_say("nominatim.openstreetmap.org", [])
    nowhere = visit(start="Xyzzy Plugh, QQ", finish="Houston, TX")
    assert nowhere.words("h1") == "Wrong turn. That’s not on my map."
    internet.will_say("router.project-osrm.org", None)
    internet.will_say("valhalla1.openstreetmap.de", None)
    no_roads = visit(start="Austin, TX", finish="Houston, TX")
    assert (no_roads.response.status_code, no_roads.words("h1")) == (
        503,
        "Road closed. Try again in a minute.",
    )


def test_what_people_type_is_never_run(client, internet):
    internet.will_say("photon.komoot.io", {"features": []})
    asked = {"start": '"><script>alert(1)</script>', "finish": "Houston, TX"}
    html = client.get("/", asked).content.decode()
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;alert(1)" in html
    answer = client.get("/trip.svg", asked)
    assert answer["Content-Type"].startswith("text/plain")
    assert answer.status_code == 400


# --- The map and the road ---------------------------------------------------------------------


@pytest.mark.parametrize("ends", EXAMPLES, ids=" to ".join)
def test_the_road_is_on_the_drawn_map_and_on_the_street_map(ends):
    trip = plan_trip(TripRequest(*ends))
    picture = drawing(trip)
    left, top, width, height = map(float, picture["view"].split())
    south_west, north_east = picture["corners"]
    (west, south), (east, north) = project([(lat, lng) for lng, lat in (south_west, north_east)])
    road = np.array(re.findall(r"(-?[\d.]+) (-?[\d.]+)", picture["route"]), dtype=float)
    assert (road >= (west - 0.1, north - 0.1)).all()
    assert (road <= (east + 0.1, south + 0.1)).all()
    # The drawn map shows more of the country, or a short road could be anywhere.
    assert min(west - left, left + width - east, north - top, top + height - south) > -0.1
    assert min(width / 1500, height / 1100) >= 1
    assert [end["name"] for end in picture["ends"]] == list(ends)
    stations = [stop.pump.station for stop in trip.fuel.stops]
    places = [road[0], road[-1], *project([(station.lat, station.lng) for station in stations])]
    for sign, (x, y) in zip([*picture["ends"], *picture["stops"]], places, strict=True):
        assert sign["left"] == pytest.approx(100 * (x - left) / width, abs=0.1)
        assert sign["top"] == pytest.approx(100 * (y - top) / height, abs=0.1)


@pytest.mark.parametrize("ends", EXAMPLES, ids=" to ".join)
def test_the_road_is_as_high_as_the_price(visit, ends):
    trip = plan_trip(TripRequest(*ends))
    page = visit(start=ends[0], finish=ends[1])
    west = trip.finish.lng < trip.start.lng

    def across(mile):
        part = 6 + 88 * mile / trip.road.length
        return 100 - part if west else part

    road = np.array(_points(page.all("path", "asphalt")[0]["d"]))
    road = road[np.argsort(road[:, 0])]
    dots = _points(page.all("path", "dots")[0]["d"])
    lines = [(p["dollars"], p["up"]) for p in profile(trip)["prices"]]
    assert len(lines) >= 2, "one line says nothing about the distance between prices"
    (low, bottom), *_, (high, top) = lines
    a_dollar = (top - bottom) / (high - low)
    shown = [
        (across(pump.mile), bottom + (pump.price - low) * a_dollar) for pump in trip.fuel.pumps
    ]
    for left, up in shown:
        if up <= 99:  # the dearest ones are above the picture
            assert min(abs(x - left) + abs(100 - y - up) for x, y in dots) < 0.12
        assert up > 100 - np.interp(left, *road.T) - 0.1, "no station is under the road"
    left, up = min(shown, key=lambda dot: dot[1])
    assert up == pytest.approx(100 - np.interp(left, *road.T), abs=0.1), "it dips to the cheapest"
    assert ("west" in page.all(kind="road")[0]["class"].split()) == west

    for post, stop in zip(page.all("a", "post"), trip.fuel.stops, strict=True):
        left = _percent(post["style"], "left")
        assert left == pytest.approx(across(stop.pump.mile), abs=0.01)
        assert 100 - _percent(post["style"], "bottom") == pytest.approx(
            np.interp(left, *road.T), abs=0.05
        )
        assert post["href"] == f"#stop-{stop.number}"


def _points(path: str) -> list[tuple[float, float]]:
    return [(float(x), float(y)) for x, y in re.findall(r"([\d.]+) (-?[\d.]+)", path)]


def _percent(style: str, name: str) -> float:
    return float(re.search(rf"\b{name}:([\d.]+)%", style)[1])


@pytest.mark.parametrize("asked", [DALLAS_HOUSTON, NEW_YORK_LOS_ANGELES], ids=["short", "long"])
def test_the_picture_names_every_stop(client, asked):
    response = client.get("/trip.svg", asked)
    assert response["Content-Type"] == "image/svg+xml"
    assert "style-src 'unsafe-inline'" in response["Content-Security-Policy"]
    assert "default-src 'none'" in response["Content-Security-Policy"]
    svg = "{http://www.w3.org/2000/svg}"
    root = ElementTree.fromstring(response.content)  # noqa: S314, it is our own
    assert root.tag == f"{svg}svg"
    says = ["".join(text.itertext()) for text in root.iter(f"{svg}text")]
    trip = client.get("/api/v1/trip", asked).json()
    assert f"${trip['total_fuel_cost']:,.2f}" in says
    for stop in trip["stops"]:
        assert says.count(str(stop["number"])) == 2, "on the map and in the table"
        assert f"{stop['city']}, {stop['state']}" in says
        assert f"${stop['price']:.3f}" in says
        assert any(text.startswith("Mile ") and stop["name"][:8] in text for text in says)

    height = float(root.get("height"))
    for group in root.iter(f"{svg}g"):
        if place := re.fullmatch(r"translate\(([-\d.]+) ([-\d.]+)\)", group.get("transform", "")):
            assert 0 <= float(place[1]) <= 1000
            assert 0 <= float(place[2]) <= height


@pytest.mark.parametrize("asked", [DALLAS_HOUSTON, NEW_YORK_LOS_ANGELES], ids=["short", "long"])
def test_the_page_shows_the_picture_that_the_api_makes(visit, client, asked):
    (shown,) = visit(**asked).all("img")
    assert shown["src"].startswith("/trip.svg?start=")
    drawn = ElementTree.fromstring(client.get(shown["src"]).content)  # noqa: S314, it is our own
    assert (shown["width"], shown["height"]) == (drawn.get("width"), drawn.get("height"))


# --- The price list ---------------------------------------------------------------------------


def test_the_messy_rows_are_in_the_price_list_and_the_numbers_are_right(visit):
    lines = (settings.DATA_DIR / "fuel-prices.csv").read_text("utf-8").splitlines()
    for row in (row for finding in FINDINGS for row in finding.rows):
        assert lines[row.line - 1] == row.before + row.problem + row.after

    rows = list(csv.DictReader(lines))
    prices = defaultdict(set)
    for row in rows:
        if row["State"] in STATES:
            prices[row["OPIS Truckstop ID"]].add(row["Retail Price"])
    with (settings.DATA_DIR / "station_positions.csv").open(encoding="utf-8") as file:
        found = Counter(row["located"] for row in csv.DictReader(file))
    says = visit().words("section", "raw-list")
    assert f"{len(rows):,} prices, and no coordinates" in says
    assert f"all {len(prices):,} stations in the USA" in says
    assert f"For {len(prices) - found.total()} of them I only know the town" in says
    assert f"{found['exit']:,} stations were found this way" in says
    assert found["store"] / len(prices) == pytest.approx(0.5, abs=0.01), "half of the stations"
    assert f"{sum(len(some) > 1 for some in prices.values())} stations have more than one" in says
    assert f"{sum(row['State'] not in STATES for row in rows)} rows are from Canada" in says
    padded = [row for row in rows if row["City"].endswith("  ")]
    assert f"{len(padded):,} rows have them" in says

    average = {number: price for number, *_, price in price_list().rows}
    assert f"the average, ${average[65092]:.3f}." in says
    dip = cheapest(plan_trip(TripRequest(*EXAMPLES[0]))).pump
    assert (dip.station.opis_id, dip.station.city) == (68368, "Waco")
    assert says.count("the cheapest fuel between New York and Los Angeles") == 1


# --- The other pages --------------------------------------------------------------------------


def test_the_page_names_the_django_it_runs_on(visit):
    major, minor, *_ = django.VERSION
    assert f"Django {major}.{minor} and" in visit().words("section", "api")


def test_my_road_goes_past_things_that_exist(visit):
    """Every chapter links to the part of this project that it is about."""
    page, repo = visit(), settings.BASE_DIR
    says = page.words("section", "syed-road")
    links = {a["text"]: a["href"] for a in page.all("a")}
    for chapter in CHAPTERS:
        assert chapter.words in says
        words, url = chapter.link
        assert links[words] == url
        if url.startswith(CODE):
            assert (repo / url.removeprefix(CODE)).is_file()
        elif url.startswith(README):
            assert url.removeprefix(README) in _headings(repo / "README.md")
        else:
            assert url.removeprefix("#") in {element.get("id") for element in page.elements}


def test_the_old_address_of_my_story_still_works(client):
    response = client.get("/driver")
    assert (response.status_code, response["Location"]) == (301, "/#syed")


def _html(page: Page) -> str:
    return page.response.content.decode()


def _headings(markdown: Path) -> set[str]:
    """The names that GitHub gives to the headings of a file."""
    titles = re.findall(r"^#+ (.+)$", markdown.read_text("utf-8"), re.M)
    return {re.sub(r"[^\w -]", "", title).strip().lower().replace(" ", "-") for title in titles}


def test_the_docs_page(visit):
    page = visit("/api/docs")
    assert 'curl "http://testserver/api/v1/trip?start=Dallas,TX&finish=Houston,TX"' in page.words()
    from_elsewhere = [
        element
        for element in page.all("script") + page.all("link")
        if (element.get("src") or element.get("href")).startswith("https://")
    ]
    assert len(from_elsewhere) == 2
    assert all(element["integrity"].startswith("sha384-") for element in from_elsewhere)


def test_a_page_that_is_not_there(visit):
    page = visit("/nowhere")
    assert page.response.status_code == 404
    assert page.words("h1") == "Dead end. Turn around."


@pytest.mark.parametrize("url", ["/", "/api/docs", "/nowhere"])
def test_scripts_only_come_from_where_we_say(client, url):
    policy = client.get(url)["Content-Security-Policy"]
    assert policy.startswith("default-src 'self'; script-src 'self' https://unpkg.com; ")
    assert "frame-ancestors 'none'" in policy


def test_the_total_only_pays_for_every_mile_if_the_tank_ends_as_it_began(visit):
    assert "buys the fuel for all 2,795 miles, in 7 stops." in visit().words()
    full = visit(**NEW_YORK_LOS_ANGELES, start_gallons=50).words()
    assert "for all 2,795 miles" not in full
    assert re.search(r"buys the fuel you still need for 2,795 miles, in \d stops\.", full)


def test_a_stop_that_cannot_be_missed_says_why(visit):
    asked = {"start_gallons": 50, "reserve_miles": 100, "stop_cost": 100}
    page = visit(start="Chicago, IL", finish="Denver, CO", **asked)
    assert "Don’t miss it. No other listed station gets you there in two stops." in page.words()


def test_a_road_without_prices_has_no_scale():
    trip = plan_trip(TripRequest("Dallas, TX", "Houston, TX"))
    assert profile(trip)["prices"]
    nothing = replace(trip, fuel=replace(trip.fuel, pumps=[], stops=[]))
    assert profile(nothing)["prices"] == []


def test_the_picture_leaves_out_an_exit_before_it_cuts_a_name(client):
    picture = client.get("/trip.svg", NEW_YORK_LOS_ANGELES).content.decode()
    assert "Mile 1,336, AKAL TRAVEL CENTER" in picture
    short = client.get("/trip.svg", {"start": "Dallas, TX", "finish": "Houston, TX"})
    assert "Mile 16, exit 271, One9 #1248" in short.content.decode()
