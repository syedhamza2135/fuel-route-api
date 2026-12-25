# Fuel route API

Give it a start and a finish in the USA. It returns the route, the cheapest places to buy fuel on the way, and what the fuel costs in total.

Django 6.1, Django REST Framework, numpy. No API keys needed.

## Run it

You need Python 3.12 or newer.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS and Linux

pip install -r requirements.txt
python manage.py migrate
python manage.py load_stations
python manage.py runserver
```

Then open:

- **JSON:** http://127.0.0.1:8000/api/trip/?start=New%20York,%20NY&finish=Los%20Angeles,%20CA
- **Map:** http://127.0.0.1:8000/?start=New%20York,%20NY&finish=Los%20Angeles,%20CA

There is a Postman collection in `postman/`. With Docker: `docker build -t fuel-route .` and `docker run -p 8000:8000 fuel-route`.

## The API

`GET /api/trip/` with query parameters, or `POST /api/trip/` with the same fields as JSON.

| Field | Required | What it is |
|---|---|---|
| `start`, `finish` | yes | A town (`Dallas, TX`, or just `Chicago`), a street address, or `lat,lng` |
| `start_full` | no | `true` if the truck leaves with a full tank that is already paid for |
| `stop_cost` | no | Dollars a stop has to save to be worth making. Default 5 |

```json
{
  "map_url": "http://127.0.0.1:8000/?start=Dallas%2C+TX&finish=Houston%2C+TX&start_full=False",
  "distance_miles": 240.0,
  "total_fuel_cost": 66.14,
  "total_gallons": 24.0,
  "average_price_on_route": 3.06,
  "saved_vs_average_price": 7.31,
  "note": null,
  "fuel_stops": [
    {
      "stop": 1,
      "mile": 17,
      "listed": true,
      "name": "One9 #1248",
      "address": "I-45, EXIT 271",
      "city": "Wilmer",
      "state": "TX",
      "price_per_gallon": 2.756,
      "gallons": 24.0,
      "cost": 66.14
    }
  ],
  "route_polyline": "q}agE`pzmQ_@^CBGF...",
  "timing": { "outside_api_calls": 1 }
}
```

Some fields are left out here. Problems come back as `{"error": "..."}` with a 4xx or 5xx status. A name that many towns share gets a 400 that asks for the state: `There is more than one "Springfield". Add the state, for example: Springfield, MO; Springfield, MA; Springfield, IL.`

## How it works

1. **Find the two places** (`places.py`). About 35,800 US towns are in the repo, so `Dallas, TX` needs no outside call. Only street addresses go to OpenStreetMap's Nominatim.
2. **Get the route** (`external.py`). One call to OSRM's free server. If it is down, a second free OSRM server is asked.
3. **Find the stations near the road** (`matching.py`). The route is cut into one point per mile, and numpy measures every station against every point.
4. **Choose the stops** (`optimizer.py`). It walks the route and keeps the cheapest way to be at each station with every amount of fuel from 0 to 500 miles. That covers every possible plan, so the result is the cheapest one, not a good guess.
5. **Remember it.** Routes are cached for a day. The same trip again makes no outside call, and neither does opening its map.

## Choices I made

The brief leaves some things open. This is what I picked and why.

- **Fuel at the start.** The truck leaves with 50 miles of fuel and arrives with 50 miles of fuel. So the trip pays for what it burns, and total gallons is miles divided by 10. If the first listed station is too far away for that, it leaves with enough to reach it and 100 miles more, and arrives with the same. Use `start_full=true` for a full tank at the start.
- **Room for error.** The truck never pulls off with less than 10 miles of fuel left, and never stops for less than 5 gallons. (That last rule can add up to a gallon to a trip. It happens in about 1 of 200.)
- **Fewer stops for a few dollars.** Each stop has to save $5 to be worth making:

  | New York to Los Angeles | Stops | Fuel |
  |---|---|---|
  | `stop_cost=0` | 10 | $859.36 |
  | `stop_cost=2` | 9 | $861.02 |
  | `stop_cost=5` (default) | 7 | $867.08 |

- **Gaps in the price list.** It has 8 stations in California, all in the far south-east, and none on I-5 south of Halsey, Oregon. If the listed stations can't get the truck through, the plan adds "any truck stop near Arbuckle, CA" at the average listed price in that state. Those stops have `"listed": false`, and the `note` says so. They are used only when nothing else works.
- **Where a station is.** The price list has no coordinates, so each station sits at the centre of its town. It counts as on the route if that is within 5 miles of the road, or 10 if 5 is not enough. The drive from the road to the pump and back counts when choosing stops, but its fuel is not in the total.
- **Repeated prices.** 568 US stations are in the list more than once, most of them with different prices and no date. I use the average.
- **Canada.** 620 rows are Canadian, so they are left out.

## Speed

Time spent in this code, on a cached route:

| Trip | Stations near the route | Time |
|---|---|---|
| Dallas to Houston | 33 | 1 ms |
| Chicago to Denver | 153 | 7 ms |
| New York to Los Angeles | 371 | 45 ms |
| Seattle to Miami | 392 | 72 ms |

The first time a trip is asked for, add one call to OSRM. The first request after a restart also reads the towns and stations into memory, about a quarter of a second.

## Tests

```bash
python manage.py test
```

33 tests, a second or two, no internet needed. The one I care about most makes 600 small random trips, solves each one by trying every possible purchase, and checks that the optimizer finds the same cost.

## What I'd fix next

- **Exact station positions.** Most addresses have an exit number, which would place a station much better than the middle of its town.
- **Truck roads.** The free OSRM server routes cars. It knows nothing about low bridges or weight limits, and near the border it can cut through Canada, like Detroit to Buffalo. A real version needs a truck profile.
- **The border.** `lat,lng` counts as in the USA if a US town is within 60 miles, so Toronto and Tijuana get through.
- **New prices.** `load_stations` can be run again with a new file, but the server has to be restarted to see them.

## How AI was used

Claude Code wrote most of this code. A second Claude agent then reviewed it from scratch and tried to break it. It found the worst bug: San Francisco to Los Angeles returned an error, because of the gap in the price list. The estimated stops come from that review.

## Data

Fuel prices are the file from the exercise. Town coordinates come from [US-Cities-Database](https://github.com/kelvins/US-Cities-Database) (MIT) and [GeoNames](https://www.geonames.org) (CC BY 4.0), joined by `scripts/build_us_places.py`, which also corrects six towns that sat 9 to 21 miles from where they are. Routes and map tiles are from [OSRM](https://project-osrm.org) and [OpenStreetMap](https://www.openstreetmap.org/copyright).
