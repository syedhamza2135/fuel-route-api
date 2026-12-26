# Dip

Dip plans where a truck should stop for fuel. Give it a start and a finish in the USA. You get a map of the road, the stops that keep the trip cheap, and the total for the fuel. It's a Django API with a web page on top.

**[Drive it](https://fuel.syedhamza.xyz)** or **[call the API](https://fuel.syedhamza.xyz/api/docs)**.

[![A painted truck drives from New York to Los Angeles on a road that goes up and down with the price of fuel](docs/drive.webp)](https://fuel.syedhamza.xyz)

This is New York to Los Angeles. There are 376 truck stops with a price on the way. Dip picks 7 of them, and the fuel comes to $878.63. A driver who fills up whenever the tank runs low pays $94 more.

The road is the price chart. Where it's high, a gallon is expensive. Where it dips, you fill up. The truck is painted the way we paint them in Pakistan, and its paint is the fuel gauge.

I used to trade with a prop firm and never knew the next price. Here I know all 376 prices before the truck leaves.

## What the brief asks for

This began as a coding exercise.

| The brief | Here |
|---|---|
| A start and a finish in the USA | A town, a ZIP code, a street address or coordinates |
| A map of the route with the fuel stops | A web page, a picture and GeoJSON. Every answer has links to all three. |
| Stops that are cost-effective | The cheapest plan there is, as long as every extra stop saves at least $10 |
| A truck with a range of 500 miles | It fills up as often as it has to, and keeps 25 miles of fuel in reserve |
| The money spent on fuel, at 10 miles to the gallon | `total_fuel_cost`, and the gallons and dollars for each stop |
| The price list that came with it | 8,155 rows, and [what I did with the messy ones](https://fuel.syedhamza.xyz/#list) |
| A free routing API, called once if possible | OSRM, once for most trips. Every answer lists its calls. |
| A quick answer | About 60 ms for a new trip on the live site |
| The latest stable Django | 6.1 |

## Run it

You need [uv](https://docs.astral.sh/uv/). There are no keys and no accounts.

```bash
uv sync
uv run python manage.py migrate
uv run python manage.py load_data
uv run python manage.py runserver
```

Then open http://127.0.0.1:8000. With Docker it is `docker build -t fuel-route .` and `docker run -p 8000:8000 fuel-route`.

For Postman, import the file in `postman/`, send the first request and open the Visualize tab.

## The API

```
GET /api/v1/trip?start=Dallas,TX&finish=Houston,TX
```

`start` and `finish` take a town, a ZIP code, a street address or `lat,lng`. The rest is optional. `POST` takes the same fields as JSON.

| Setting | Default | Range | What it is |
|---|---|---|---|
| `start_gallons` | 25 | 3 to 50 | Fuel in the tank at the start. The tank holds 50. |
| `finish_gallons` | what it started with, up to 25 | 3 to 50 | Fuel to have left at the finish |
| `reserve_miles` | 25 | 0 to 100 | Never pull off the road with less than this |
| `stop_cost` | 10 | 0 to 1,000 | Dollars an extra stop has to save |
| `stops` | the best number | 0 to 50 | Ask for this many instead |

The answer, with some fields left out:

```json
{
  "distance_miles": 240.0,
  "total_fuel_cost": 66.28,
  "total_gallons": 24.05,
  "saved": 6.77,
  "stops": [
    {
      "number": 1,
      "mile": 15.8,
      "name": "One9 #1248",
      "address": "I-45, EXIT 271",
      "city": "Wilmer",
      "state": "TX",
      "price": 2.756,
      "gallons": 24.05,
      "cost": 66.28,
      "why": "Buy 24.1 gallons. You’ll arrive with 25 gallons left. The cheapest of 29 stations within reach.",
      "backup": { "name": "PWI #172", "city": "Palmer", "costs_more": 0.48 }
    }
  ],
  "map": { "page": "...", "image": "...", "geojson": "..." },
  "timing": { "total_ms": 4, "outside_calls": [] }
}
```

An error says what to change:

```json
{
  "status": 400,
  "code": "ambiguous_place",
  "detail": "There are 27 towns called Springfield. Add the state.",
  "field": "start",
  "suggestions": ["Springfield, MO", "Springfield, MA", "Springfield, IL"]
}
```

## How it works

1. **Places.** 35,718 towns and 40,977 ZIP codes are in the repo, so most trips need no lookup. A street address goes to Photon, or to Nominatim if Photon is down.
2. **Road.** One call to OSRM. If the road cuts through Canada, a second call asks for one that doesn't. If OSRM is down, Valhalla gets the question.
3. **Stations.** numpy measures how far all 6,626 stations are from the road, and keeps the ones within 5 miles.
4. **Stops.** Say the truck is at mile 100 with fuel for 300 miles. It can get to mile 400. Fifty miles later it has fuel for 250, and it can still get to mile 400. Only buying fuel changes that number. So there are about two amounts worth trying at each station: a full tank, or just enough to get to a cheaper one. [`optimizer.py`](planner/optimizer.py) tries them all and keeps the cheapest plan for each number of stops.
5. **Reasons.** Each stop says what to do, why, and what the second choice is.
6. **The drawing.** The road's height is the highest smooth line that stays under every price, so no station is ever below the road. [`profile.py`](planner/web/profile.py) builds it from parabolas. The page is drawn on the server and works without JavaScript.

The usual shortcut is to drive to the cheapest station in range, fill up and repeat. From Seattle to Miami that makes 16 stops and costs $1,018.60. Dip makes 9 and pays $1,014.17. From New York to Los Angeles the shortcut also makes 16 stops, for $868.17. That's $10 less than Dip's 7 stops. With `stop_cost=0` Dip gets it down to $858.75, with 14 stops.

[ARCHITECTURE.md](ARCHITECTURE.md) is a map of the code.

## What the brief left open

- **Fuel at the start.** Half a tank, and the same again at the finish, so the trip pays for what it burns. With a full tank at the start, the first 475 miles would look free.
- **"Cost-effective".** An extra stop has to save $10. A stop takes about 20 minutes, and that's about $10 of a driver's time at [$28.19 an hour](https://www.bls.gov/ooh/transportation-and-material-moving/heavy-and-tractor-trailer-truck-drivers.htm). `stop_cost` changes it, and `stop_cost=0` gets the cheapest plan of all.
- **Running low.** The truck never pulls off the road with less than 25 miles of fuel. `reserve_miles=0` drives it empty.
- **Where the stations are.** The price list has no coordinates, so I had to find 6,626 stations. The big chains publish where their stores are, and that placed half of them. Most of the others I placed at their exit, or where their road passes the town. For 95 of them I only know the town. `located` says how each one was found.
- **Stations listed twice.** 568 of them, 487 with different prices, and nothing says which price is newer. I use the average.
- **Holes in the list.** California has 8 stations, all in the far south-east. If a road has no listed station, or a hole that a full tank can't cross, the plan puts in a stop at the average price of the state and marks it `estimated`. From Los Angeles to San Diego that's about $58.
- **Short trips.** Half a tank gets the truck from New York to Philadelphia without stopping. The plan has a stop anyway, to replace the 10 gallons it burns. Otherwise the total would be $0.
- **Canada.** Both ends have to be in the USA, so I keep the road there too. The quickest way from Detroit to Buffalo runs through Ontario. This one goes by way of Cleveland, and a note says that it's 105 miles longer. The 620 Canadian rows of the list are left out.
- **"A map".** You get three: a page, a picture and GeoJSON.
- **What you save.** It's measured against a driver who ignores prices and fills up as late as the tank allows.

## How fast it is

| Trip | Miles | Stations | Stops | Fuel | Saved | Time |
|---|---|---|---|---|---|---|
| New York to Los Angeles | 2,795 | 376 | 7 | $878.63 | $93.98 | 51 ms |
| Dallas to Houston | 240 | 29 | 1 | $66.28 | $6.77 | 4 ms |
| Chicago to Denver | 1,005 | 162 | 3 | $292.01 | $25.87 | 16 ms |
| Detroit to Buffalo | 361 | 65 | 1 | $111.41 | $28.09 | 7 ms |
| Seattle to Miami | 3,324 | 403 | 9 | $1,014.17 | $169.48 | 72 ms |

The time is the middle one of 15 runs of `scripts/benchmark.py` on my laptop. The first run of a trip takes longer, up to 170 ms. The roads of these five are in the repo, so they need no outside call. Most other trips make one, and none when somebody asks again within a day.

The live site runs in Frankfurt, close to the routing servers. A new trip takes it about 60 ms, and half of that is the call for the road. That's the middle one of eight drives of 1,100 to 1,500 miles that nobody had asked for before. Your request still has to get to Frankfurt and back. `timing` in every answer has its own numbers.

## Tests

`uv run pytest` takes half a minute and never goes online. The test I care about most makes 600 small random trips, works out every possible plan for each one, and checks that the planner finds the same cost.

I test the tests too. [`tests/planted_bugs.py`](tests/planted_bugs.py) is a list of 155 mistakes, like "The way back from a pump is free". `scripts/plant_bugs.py` makes them one at a time, in a copy of the code, and a test has to fail each time. When I started with 104 of them, 27 got past the tests. Now none of the 155 does.

## What it doesn't do

- OSRM's free server routes cars. It knows nothing about low bridges or weight limits.
- The prices have no date. They're the list that came with the exercise.
- There are no tolls and no fuel taxes by state.
- A detour is a straight line to the pump and back, so a station across a river looks closer than it is.
- The cache and the request limits live in one process. With more than one server they'd have to move to something shared, like Redis.

## How I used AI

Claude Code wrote most of this code. I had it read up on the problem first, and keep a map of the code so that anyone can find their way around. I gave the direction and turned down what wasn't good enough, including two whole versions of the page. Separate AI reviewers went through the code, the data, the API and the page, and the first round came back with 93 findings. The tests are this strict so that nobody has to take an AI's word for the total, or mine.

## Credits

Roads are from [OSRM](https://project-osrm.org) and [Valhalla](https://valhalla.github.io/valhalla/), with data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Map tiles are from [OpenFreeMap](https://openfreemap.org). [data/README.md](data/README.md) says where every file comes from.

The typeface is [Schibsted Grotesk](https://github.com/schibsted/schibsted-grotesk).

I'm Syed Hamza. [My road has a dip too](https://fuel.syedhamza.xyz/#syed), and [my site](https://syedhamza.xyz) has my email.
