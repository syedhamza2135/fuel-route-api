"""Rebuild data/example_roads.json, the roads of the trips that the front page offers.

They are only used when no routing service answers, so that the front page always works.

    uv run python scripts/store_example_roads.py
"""

import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.core.cache import cache  # noqa: E402

from planner import internet, routing  # noqa: E402
from planner.geometry import encode  # noqa: E402
from planner.places import find_place  # noqa: E402
from planner.regions import miles_outside  # noqa: E402
from planner.web.views import EXAMPLES  # noqa: E402


def main():
    found = {}
    cache.clear()
    for example in EXAMPLES:
        start, finish = ((spot.lat, spot.lng) for spot in map(find_place, example))
        for stops in ((start, finish), (start, routing.AROUND_LAKE_ERIE, finish)):
            road = internet.fetch_road(*stops)
            found[internet.road_key(stops)] = {
                "miles": round(road.length, 2),
                "line": encode(road.points),
            }
            if miles_outside(road) <= routing.SLACK:
                break
    today = date.today()
    kept = {"day": f"{today.day} {today:%B %Y}", "roads": found}
    (ROOT / "data" / "example_roads.json").write_text(
        json.dumps(kept, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"Stored {len(found)} roads.")


if __name__ == "__main__":
    main()
