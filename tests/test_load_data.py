"""What load_data makes of the price list. The README gives these numbers."""

from collections import Counter, defaultdict
from statistics import mean

import pytest

from planner.models import Price, Station
from planner.names import STATES

pytestmark = pytest.mark.django_db


def test_every_station_says_how_its_position_is_known():
    assert Counter(Station.objects.values_list("located", flat=True)) == {
        "store": 3302,
        "exit": 1661,
        "road": 1568,
        "town": 95,
    }
    assert Station.objects.exclude(street="").count() == 3299


def test_a_station_that_is_listed_twice_gets_the_average():
    prices = defaultdict(list)
    for station, dollars in Price.objects.values_list("station_id", "dollars"):
        prices[station].append(dollars)
    assert sum(len(found) > 1 for found in prices.values()) == 568
    assert sum(len(set(found)) > 1 for found in prices.values()) == 487
    for station, price in Station.objects.values_list("pk", "price"):
        assert price == pytest.approx(float(mean(prices[station])), abs=0.0006)


def test_leaves_canada_out():
    assert set(Station.objects.values_list("state", flat=True)) <= set(STATES)
    assert Price.objects.count() == 8151 - 620
