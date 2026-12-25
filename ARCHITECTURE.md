# Code map

Where things are, so that you can find them without searching. Update it in the same commit as the code.

## One trip, in order

`planner/trip.py` is the whole flow. Read it first. `plan_trip(Ask)` returns a `Trip`.

| Step | File | What it does |
|---|---|---|
| 1. Places | `planner/places.py`, `names.py` | A town, ZIP code or `lat,lng` from our own data. Anything else is an address lookup. |
| 2. Road | `planner/routing.py`, `regions.py` | One call for the road. A second one, by way of Cleveland, if the first goes through Canada. |
| 3. Stations | `planner/stations.py` | Listed stations within 5 miles of the road, and estimated ones where the list has a gap. |
| 4. Stops | `planner/optimizer.py` | The cheapest plan for each number of stops. Numbers in, numbers out. |
| 5. Reasons | `planner/reasons.py` | Why each stop was picked, and what to know before trusting the total. |

## The rest

| File | What it does |
|---|---|
| `planner/geometry.py` | Polylines, simplifying, mile marks, distance from the road. Only numpy. |
| `planner/internet.py` | The only code that talks to other servers: OSRM, Valhalla, Photon, Nominatim. |
| `planner/problems.py` | Errors as RFC 9457 problem details. |
| `planner/models.py` | `Station`, `Price` (one per row of the price list) and `Place`. |
| `planner/management/commands/load_data.py` | Fills the database from `data/`. |
| `planner/api/` | `views.py`, `serializers.py` (the docs page is built from it), `urls.py`. |
| `planner/web/` | The page: `views.py`, `atlas.py` (map as SVG), `chart.py` (prices by mile), `driver.py` (who made this). |
| `planner/static/planner/` | `page.js` and `map.js` are extras that talk through document events. The page works without them. |
| `config/settings.py` | The truck's numbers and the outside services are at the bottom. |
| `scripts/` | Rebuild the files in `data/`. Not needed to run the app. |
| `tests/` | `conftest.py` loads the real data and blocks the internet. Recorded answers are in `fixtures/`. |

## Commands

```
uv sync
uv run python manage.py load_data
uv run python manage.py runserver
uv run pytest -n 4
uv run ruff check . && uv run mypy
```
