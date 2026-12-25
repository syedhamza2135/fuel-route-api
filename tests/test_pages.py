"""The pages as a browser gets them, before any script has run."""

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import numpy as np
import pytest
from django.conf import settings
from django.template.defaultfilters import floatformat

from planner.trip import TripRequest, plan_trip
from planner.web.atlas import drawing, project
from planner.web.driver import CODE, LOG
from planner.web.views import EXAMPLES

pytestmark = pytest.mark.django_db

DALLAS_HOUSTON = {"start": "Dallas, TX", "finish": "Houston, TX"}
NEW_YORK_LOS_ANGELES = dict(zip(("start", "finish"), EXAMPLES[0], strict=True))
CALIFORNIA = {"start": "San Francisco, CA", "finish": "Los Angeles, CA"}


class Page(HTMLParser):
    """Every element with the words inside it. A tag that is never closed is an error."""

    NO_END = {"meta", "link", "input", "br"}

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
    assert page.words("h1") == "New York, NY to Los Angeles, CA"
    assert "s-maxage" in page.response["Cache-Control"], "a CDN can keep it"
    assert internet.asked == []


@pytest.mark.parametrize("asked", [DALLAS_HOUSTON, NEW_YORK_LOS_ANGELES], ids=["short", "long"])
def test_the_page_says_the_same_as_the_api(visit, client, asked):
    page, answer = visit(**asked), client.get("/api/v1/trip", asked).json()
    cost, stops = f"${answer['total_fuel_cost']:,.2f}", answer["stops"]
    assert page.words("p", "dollars") == cost
    assert cost in page.words("title")
    assert f"${answer['saved']:,.0f} less" in page.words("section", "total")
    assert f"{answer['distance_miles']:,.0f} miles at 10 mpg" in page.words("p", "adds-up")

    rows = page.all("summary")[1:]  # the first one folds a part of the form
    assert len(rows) == len(stops)
    for row, reason, stop in zip(rows, page.all("div", "reason"), stops, strict=True):
        says = " ".join(row["text"].split())
        assert says.startswith(f"{stop['number']} Stop {stop['number']}: {stop['city']}")
        assert _miles("Mile", says) == pytest.approx(stop["mile"], abs=0.55)  # rounded twice
        assert f"${stop['price']:.3f}" in says
        assert f"{floatformat(stop['gallons'], 1)} gal, ${stop['cost']:.2f}" in says
        assert stop["why"] in reason["text"]
        assert stop["name"] in reason["text"]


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
    options, cost = page.links("options"), _dollars(page.words("p", "dollars"))
    assert len(options) >= 5
    for says, url in options.items():
        stops, sign, dollars = re.fullmatch(r"(\d+) stops?, ([+\u2212]?)(\$[\d.]+)", says).groups()
        there = visit(url)
        assert len(there.all("details")[1:]) == int(stops)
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
        assert {name: there[name] for name in ("number", "price", "gallons", "cost")} == {
            name: stop[name] for name in ("number", "price", "gallons", "cost")
        }
        assert (there["mile"], there["before"], there["after"]) == pytest.approx(
            (stop["mile"], stop["tank_before"], stop["tank_after"]), abs=0.051
        )
    assert (drive["gallons"], drive["tank"], drive["mpg"], drive["reserve"]) == (25, 50, 10, 25)


def test_a_trip_without_a_stop(visit):
    page = visit(**DALLAS_HOUSTON, start_gallons=50)
    assert page.words("p", "dollars") == "$0"
    assert page.words("p", "adds-up").startswith("No stop needed.")
    assert "Fuel in the tank" in page.words("section", "stops")
    assert not page.all(kind="options")
    assert not page.all(kind="sheet-to-copy")


def test_a_trip_where_the_price_list_has_no_stations(visit, internet):
    internet.has_roads("san_francisco_los_angeles")
    page = visit(**CALIFORNIA)
    assert page.words("p", "dollars").startswith("About $")
    assert page.words("figure", "chart").startswith("No listed prices on this road")
    signs = page.all(kind="service-sign")
    assert len(signs) == 3, "one in the list, one on the map and one on the chart"
    assert all("guess" in sign["class"] for sign in signs)
    assert "gallons at about $" in page.words("pre", "sheet-to-copy")
    assert "is an estimate" in page.words("pre", "sheet-to-copy")


def test_empty_boxes_and_words_we_do_not_know_are_ignored(visit):
    page = visit(**DALLAS_HOUSTON, start_gallons="", stop_cost="", utm_source="somewhere")
    assert page.response.status_code == 200


# --- Problems ---------------------------------------------------------------------------------


def test_a_problem_is_explained_next_to_the_form(visit):
    page = visit(start="Springfield", finish="Houston, TX")
    assert page.response.status_code == 400
    assert "s-maxage" not in page.response.get("Cache-Control", "")
    assert page.words("div", "problem").startswith("There are 27 towns called Springfield.")
    start, finish = page.all("input")[:2]
    assert (start["value"], finish["value"]) == ("Springfield", "Houston, TX")
    assert (start["aria-invalid"], start["aria-describedby"]) == ("true", "problem")
    assert "aria-invalid" not in finish


def test_one_click_on_a_suggestion_fixes_it(visit, internet):
    internet.has_roads("dallas_houston")  # any road will do here
    suggestions = visit(start="Dallsa, TX", finish="Houston, TX").links("problem")
    assert "Dallas, TX" in suggestions
    assert visit(suggestions["Dallas, TX"]).words("h1") == "Dallas, TX to Houston, TX"


def test_a_wrong_number_opens_the_part_of_the_form_that_it_is_in(visit):
    page = visit(**DALLAS_HOUSTON, start_gallons="60")
    assert page.response.status_code == 400
    assert "50" in page.words("div", "problem")
    assert "open" in page.all("details", "more")[0]
    (wrong,) = [box for box in page.all("input") if "aria-invalid" in box]
    assert (wrong["name"], wrong["value"]) == ("start_gallons", "60")


def test_what_people_type_is_never_run(client, internet):
    internet.will_say("photon.komoot.io", {"features": []})
    asked = {"start": '"><script>alert(1)</script>', "finish": "Houston, TX"}
    html = client.get("/", asked).content.decode()
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;alert(1)" in html
    answer = client.get("/trip.svg", asked)
    assert answer["Content-Type"].startswith("text/plain")
    assert answer.status_code == 400


# --- The map and the chart --------------------------------------------------------------------


@pytest.mark.parametrize("ends", EXAMPLES, ids=" to ".join)
def test_the_drawn_map_shows_the_same_place_as_the_interactive_one(ends):
    trip = plan_trip(TripRequest(*ends))
    picture = drawing(trip)
    left, top, width, height = map(float, picture["view"].split())
    south_west, north_east = picture["corners"]
    corners = project([(lat, lng) for lng, lat in (south_west, north_east)])
    assert corners == pytest.approx(np.array([(left, top + height), (left + width, top)]), abs=0.1)

    road = np.array(re.findall(r"(-?[\d.]+) (-?[\d.]+)", picture["route"]), dtype=float)
    assert (road >= (left - 0.1, top - 0.1)).all()
    assert (road <= (left + width + 0.1, top + height + 0.1)).all()
    assert [end["name"] for end in picture["ends"]] == list(ends)
    stations = [stop.pump.station for stop in trip.fuel.stops]
    places = [road[0], road[-1], *project([(station.lat, station.lng) for station in stations])]
    for sign, (x, y) in zip([*picture["ends"], *picture["stops"]], places, strict=True):
        assert sign["left"] == pytest.approx(100 * (x - left) / width, abs=0.1)
        assert sign["top"] == pytest.approx(100 * (y - top) / height, abs=0.1)


@pytest.mark.parametrize("ends", EXAMPLES, ids=" to ".join)
def test_the_chart_has_every_station_at_its_mile_and_price(visit, ends):
    trip = plan_trip(TripRequest(*ends))
    page = visit(start=ends[0], finish=ends[1])
    dots = re.findall(r"M([\d.]+) ([\d.]+)h0", page.all("path", "dots")[0]["d"])
    assert len(dots) == len(trip.fuel.pumps)
    places = {(float(x), float(y)) for x, y in dots}
    lines = {
        float(label["text"].strip("$")): 100 - _percent(label["style"], "bottom")
        for label in page.all("span", "price")
    }
    (low, bottom), *_, (high, top) = sorted(lines.items())
    for pump in trip.fuel.pumps:
        across = 100 * pump.mile / trip.road.length
        down = bottom + (pump.price - low) / (high - low) * (top - bottom)
        near = min(abs(x - across) + abs(y - down) for x, y in places)
        assert near < 0.25
    assert low - 0.05 <= min(pump.price for pump in trip.fuel.pumps)

    level = re.findall(r"([\d.]+) ([\d.]+)", page.all("path", "line")[-1]["d"])
    fuel = [(0, trip.request.start_gallons)]
    for stop in trip.fuel.stops:
        fuel += [(stop.pump.mile, stop.tank_before), (stop.pump.mile, stop.tank_after)]
    fuel.append((trip.road.length, trip.fuel.arrives_with))
    for (x, y), (mile, gallons) in zip(level, fuel, strict=True):
        assert float(x) == pytest.approx(100 * mile / trip.road.length, abs=0.01)
        assert 100 - float(y) == pytest.approx(100 * gallons / 50, abs=0.1)

    signs = page.all("button", "service-sign")
    for sign, stop in zip(signs, trip.fuel.stops, strict=True):
        assert _percent(sign["style"], "left") == pytest.approx(
            100 * stop.pump.mile / trip.road.length, abs=0.01
        )
        assert float(sign["data-from"]) <= _percent(sign["style"], "left") <= float(sign["data-to"])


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


# --- The other pages --------------------------------------------------------------------------


def test_the_driver_page_can_prove_what_it_says(visit):
    """Every claim has a link next to it, and every link goes somewhere."""
    page, repo = visit("/driver"), settings.BASE_DIR
    says = page.words()
    for entry in LOG:
        assert entry.what in says
        assert entry.here in says
        words, url = entry.proof
        assert {"text": words, "href": url}.items() <= {
            key: value for a in page.all("a") if a["text"] == words for key, value in a.items()
        }.items()
        if url.startswith(CODE):
            path, _, heading = url.removeprefix(CODE).partition("#")
            assert (repo / path).is_file()
            assert not heading or heading in _headings(repo / path)
        else:
            assert visit(url.partition("#")[0]).response.status_code in (200, 400)
            assert not url.partition("#")[2] or f'id="{url.partition("#")[2]}"' in _html(visit("/"))
    assert "600 small random trips" in says
    assert "@settings(max_examples=600" in (repo / "tests/test_optimizer.py").read_text("utf-8")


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
    assert page.words("h1") == "There is no page at this address"


@pytest.mark.parametrize("url", ["/", "/driver", "/api/docs", "/nowhere"])
def test_scripts_only_come_from_where_we_say(client, url):
    policy = client.get(url)["Content-Security-Policy"]
    assert policy.startswith("default-src 'self'; script-src 'self' https://unpkg.com; ")
    assert "frame-ancestors 'none'" in policy
