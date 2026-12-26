"""What the example trips cost and how long they take. The README's table comes from here.

    uv run python scripts/benchmark.py

The last columns are the usual short answer to this problem: drive to the cheapest station in
range, fill up, and repeat.
"""

import os
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

sys.path.append(str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.conf import settings  # noqa: E402

from planner.trip import Trip, TripRequest, plan_trip  # noqa: E402
from planner.web.views import EXAMPLES  # noqa: E402


def greedy(trip: Trip) -> tuple[int, float]:
    """Stops and dollars. At the last station it buys just enough to finish."""
    ask, mpg = trip.request, settings.MILES_PER_GALLON
    at = ask.start_gallons * mpg - ask.reserve_miles  # the mile it can get to without buying
    goal = trip.road.length + trip.fuel.arrives_with * mpg - ask.reserve_miles
    pumps, stops, cost = trip.fuel.pumps, 0, 0.0
    while at < goal:
        in_range = [p for p in pumps if p.mile + max(p.detour - ask.reserve_miles, 0) <= at]
        best = min(in_range, key=lambda pump: pump.price)
        to = min(best.mile + settings.TANK_MILES - ask.reserve_miles - best.detour, goal)
        gallons = round((to - at + 2 * best.detour) / mpg, 2)
        cost += round(gallons * best.price, 2)  # to the cent, like the plan's own bill
        pumps, stops, at = [p for p in pumps if p.mile > best.mile], stops + 1, to
    return stops, cost


def main():
    print(
        f"{'Trip':24} {'miles':>5} {'stations':>8} {'stops':>5} {'cost':>9} {'saved':>7} "
        f"{'ms':>4} {'first ms':>8} {'calls':>5}   {'greedy':>14}"
    )
    for start, finish in EXAMPLES:
        request = TripRequest(start, finish)
        first = plan_trip(request)
        times = []
        for _ in range(15):
            began = perf_counter()
            trip = plan_trip(request)
            times.append(1000 * (perf_counter() - began))
        stops, cost = greedy(trip)
        print(
            f"{start.split(',')[0] + ' to ' + finish.split(',')[0]:24} {trip.road.length:5,.0f} "
            f"{len(trip.fuel.pumps):8} {len(trip.fuel.stops):5} {trip.fuel.cost:9,.2f} "
            f"{trip.fuel.saved or 0:7.2f} {median(times):4.0f} {first.took_ms:8} "
            f"{len(first.calls):5}   {stops:2} {cost:11,.2f}"
        )


if __name__ == "__main__":
    main()
