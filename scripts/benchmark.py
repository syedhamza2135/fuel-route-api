"""How long a trip takes in this code, once its road is known. The README's table comes from here.

uv run python scripts/benchmark.py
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

from planner.trip import Ask, plan_trip  # noqa: E402
from planner.web.views import EXAMPLES  # noqa: E402


def main():
    print(
        f"{'Trip':30} {'miles':>6} {'stations':>8} {'stops':>5} {'cost':>9} {'saved':>8} {'ms':>4}"
    )
    for start, finish in EXAMPLES:
        ask = Ask(start, finish)
        first = plan_trip(ask)  # asks the routing service, and remembers the road
        times = []
        for _ in range(15):
            began = perf_counter()
            trip = plan_trip(ask)
            times.append(1000 * (perf_counter() - began))
        assert not trip.calls
        print(
            f"{start.split(',')[0] + ' to ' + finish.split(',')[0]:30} {trip.road.length:6,.0f} "
            f"{len(trip.pumps):8} {len(trip.stops):5} {trip.cost:9,.2f} {trip.saved or 0:8.2f} "
            f"{median(times):4.0f}   first time: {first.took_ms} ms, of which "
            f"{sum(ms for _, ms in first.calls)} waiting for {len(first.calls)} call(s)"
        )


if __name__ == "__main__":
    main()
