# Code map

Where things are, so that nobody has to search. It changes in the same commit as the code.

## One trip, from question to answer

`planner/trip.py` is the whole flow on one screen, so start there. `plan_trip(TripRequest)` returns a `Trip`. The API, the page and the picture are three ways to show one.

| Step | File | What it does |
|---|---|---|
| Question | `planner/inputs.py` | What can be asked for, with limits and defaults. The page and the API share it. |
| Places | `planner/places.py`, `names.py` | A town, ZIP code or point from our own data. Anything else is an address lookup. |
| Road | `planner/routing.py`, `regions.py` | One road that stays in the USA. `regions.py` knows which state a point is in. |
| Stations | `planner/stations.py` | Listed stations within 5 miles of the road, and estimated ones where the list has a hole. |
| Stops | `planner/fuel.py`, `optimizer.py` | `optimizer.py` finds the cheapest plans and only knows numbers. `fuel.py` turns them into gallons, dollars and next best stations. |
| Reasons | `planner/reasons.py` | Why each stop was picked, and why that much fuel. |

## The rest

| Where | What is there |
|---|---|
| `planner/clients.py` | The only code that talks to other servers. It has the time limits, the request limits and the break for a server that fails. |
| `planner/geometry.py` | A road as arrays: polylines, mile marks, distances. Only numpy. |
| `planner/problems.py` | `TripProblem`, for everything that can be wrong with a trip. |
| `planner/models.py` | `Station`, `Price` (one for each row of the list), `Town` and `ZipCode`. |
| `planner/management/commands/load_data.py` | Fills the database from `data/`. |
| `planner/api/` | `views.py`, `serializers.py` (what comes out), `geojson.py`, `problems.py` (every error in one shape), `schema.py` (the docs). |
| `planner/web/` | `views.py`, `atlas.py` (the map, drawn here), `chart.py` (prices by the mile), `picture.py` (`/trip.svg`), `driver.py` (who made this). |
| `planner/templates/planner/` | `trip.html` is the page. The smaller files are parts of it. |
| `planner/static/planner/` | `page.js` (form and list), `map.js` (web map), `drive.js` ("Drive it"), `road.js` (shared), `docs.js`. They talk through events on the document, and the page works without them. |
| `config/` | `settings.py` (the truck's numbers and the outside services are at the bottom), `middleware.py` (lets other sites call the API). |
| `data/`, `scripts/` | The data, and the scripts that made it. `data/README.md` has the sources. |
| `tests/` | One file for each part. `conftest.py` loads the real data and stands in for the internet. Recorded answers are in `fixtures/`. |
| `vercel.json`, `pyproject.toml` | Vercel puts every push to `main` online. Its build fills the database, and after that the file is only read. It runs in Frankfurt because the routing servers are in Germany. |
| `Dockerfile`, `.github/` | The same app in a container, and the checks that run on every push. |

## If you want to

| | |
|---|---|
| use another truck | Change `TANK_MILES` and `MILES_PER_GALLON` in `config/settings.py`. |
| load new prices | Replace `data/fuel-prices.csv`, run `load_data` and restart the server. |
| add a setting | Add it to `inputs.py`, to `TripRequest` in `trip.py` and to the form in `trip.html`. The docs follow by themselves. |
| use another routing service | Add it to `fetch_road` in `clients.py`. |
| see what a change does | Run `scripts/benchmark.py`. The plans of the example trips are also in `tests/test_trip.py`. |

## Commands

```bash
uv run python manage.py runserver
uv run pytest -n 4
uv run ruff check . && uv run ruff format . && uv run mypy
```
