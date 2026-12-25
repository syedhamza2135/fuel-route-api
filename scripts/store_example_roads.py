"""Rebuild data/example_roads.json, the roads of the trips that the front page offers.

With their road in the repo, those trips never wait for a routing service.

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

from planner import clients, routing  # noqa: E402
from planner.geometry import encode  # noqa: E402
from planner.places import find_place  # noqa: E402
from planner.web.views import EXAMPLES  # noqa: E402


def main():
    found = {}

    def ask(*stops):
        road = clients._from_osrm(stops)
        if road is None:
            sys.exit("OSRM is not answering. Nothing was changed.")
        found[clients.road_key(stops)] = {
            "miles": round(road.length, 2),
            "line": encode(road.points),
        }
        return road

    clients.fetch_road = ask  # everything find_road asks for, without the cache or the old file
    for example in EXAMPLES:
        routing.find_road(*map(find_place, example))
    today = date.today()
    kept = {"day": f"{today.day} {today:%B %Y}", "roads": found}
    (ROOT / "data" / "example_roads.json").write_text(
        json.dumps(kept, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"Stored {len(found)} roads.")


if __name__ == "__main__":
    main()
