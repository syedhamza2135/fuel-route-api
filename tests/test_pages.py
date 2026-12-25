from html.parser import HTMLParser
from xml.etree import ElementTree

import pytest

pytestmark = pytest.mark.django_db

DALLAS_HOUSTON = {"start": "Dallas, TX", "finish": "Houston, TX"}


@pytest.fixture
def page(client, internet):
    internet.has_roads("dallas_houston")
    return lambda **query: client.get("/", DALLAS_HOUSTON | query)


def test_shows_the_trip_without_any_javascript(page):
    html = page().content.decode()
    for words in ("Dallas, TX to Houston, TX", "240 miles", "Wilmer, TX", 'class="route line"'):
        assert words in html


def test_opens_on_an_example(client, internet):
    internet.has_roads("chicago_denver")  # any road will do here
    assert "New York, NY to Los Angeles, CA" in client.get("/").content.decode()


def test_every_tag_is_closed(page):
    class Checker(HTMLParser):
        void = {"meta", "link", "input", "br", "path", "circle", "rect"}
        open = []

        def handle_starttag(self, tag, attrs):
            if tag not in self.void:
                self.open.append(tag)

        def handle_endtag(self, tag):
            if tag not in self.void:
                assert self.open.pop() == tag

    checker = Checker()
    checker.feed(page().content.decode())
    assert checker.open == []


def test_a_problem_is_explained_next_to_the_form(page):
    response = page(start="Springfield")
    html = response.content.decode()
    assert response.status_code == 400
    assert "towns called Springfield" in html
    assert 'name="start" value="Springfield, MO"' in html, "one click fixes it"
    assert "Houston, TX" in html, "the other answer is still there"


def test_what_people_type_is_never_run(page, internet):
    internet.will_say("photon.komoot.io", {"features": []})
    html = page(start="<script>alert(1)</script>").content.decode()
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;alert(1)" in html


def test_empty_boxes_mean_the_default(page):
    assert page(start_gallons="", stop_cost="").status_code == 200


def test_the_map_picture_is_a_proper_svg(client, internet):
    internet.has_roads("chicago_denver")
    response = client.get("/trip.svg", {"start": "Chicago", "finish": "Denver"})
    root = ElementTree.fromstring(response.content)  # noqa: S314, it is our own
    assert root.tag == "{http://www.w3.org/2000/svg}svg"
    texts = [text.text for text in root.iter("{http://www.w3.org/2000/svg}text")]
    assert {"1", "2", "3", "IA", "NE"} <= set(texts)


def test_the_caption_does_not_cover_the_road(client, internet):
    internet.has_roads("dallas_houston")  # north to south, so it reaches the bottom of the map
    root = ElementTree.fromstring(client.get("/trip.svg", DALLAS_HOUSTON).content)  # noqa: S314
    road = root.find(".//*[@class='route line']").get("d")
    caption = root.find(".//*[@class='foot']").get("transform")
    lowest = max(float(point.split()[1]) for point in road.strip("M").split("L"))
    assert lowest < float(caption.split()[1].rstrip(")"))


def test_the_driver_page_and_the_api_tell_the_same_story(client):
    html = client.get("/driver").content.decode()
    driver = client.get("/api/v1/driver").json()
    for entry in driver["log"]:
        assert entry["what"] in html
        assert entry["here"] in html


def test_scripts_only_come_from_where_we_say(page):
    policy = page()["Content-Security-Policy"]
    assert "script-src 'self' https://unpkg.com;" in policy
