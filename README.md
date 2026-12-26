# Dip

**Buy the dip. It’s in Nebraska.**

[![A painted truck drives from New York to Los Angeles on a road that goes up and down with the price of fuel](docs/drive.gif)](https://fuel.syedhamza.xyz)

A truck drives from New York to Los Angeles. There are 376 truck stops with a price on the way, and it has to pick. Dip finds the cheapest plan: 7 stops, $878.63. A driver who fills up whenever the tank runs low pays $94 more.

The road in the picture is the price chart. Where it's high, a gallon is expensive. Where it dips, you fill up. The truck is painted the way we paint them in Pakistan, and the paint is the fuel gauge.

I used to trade with a prop firm, where you never get to see the rest of the chart. On a road you do. So there is one right answer, and this finds it.

**[Drive it](https://fuel.syedhamza.xyz)** or **[call the API](https://fuel.syedhamza.xyz/api/docs)**. It runs on Django 6.1, the latest stable release as of December 2026, with Django REST Framework.

It began as a coding exercise: 8,151 rows of fuel prices, a truck that does 500 miles on a tank at 10 miles to the gallon, and one question. Where should it stop?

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
4. **Stops.** Say the truck is at mile 100, with fuel for 300 more. It can get to mile 400. Fifty miles later that's still mile 400. Driving doesn't change it, only buying fuel does. So at each station there are about two amounts worth trying: a full tank, or just enough for a cheaper station ahead. [`optimizer.py`](planner/optimizer.py) tries them all and keeps the cheapest plan for each number of stops.
5. **Reasons.** Each stop says what to do, why, and where to go if you miss it.
6. **The drawing.** The road's height is the highest smooth line that stays under every price, so no station is ever below the road. [`profile.py`](planner/web/profile.py) builds it from parabolas. The page is drawn on the server and works without JavaScript.

The usual shortcut is to drive to the cheapest station in range, fill up and repeat. From Seattle to Miami that takes 16 stops and $1,018.60. This planner takes 9 stops and $1,014.17.

[ARCHITECTURE.md](ARCHITECTURE.md) is a map of the code.

## What the brief left open

- **Fuel at the start.** Half a tank, and the same again at the finish, so the trip pays for what it burns. With a full tank at the start, the first 475 miles would look free.
- **"Optimal".** The cheapest plan, except that an extra stop has to save $10. That's about 20 minutes of a driver's time at [$28.19 an hour](https://www.bls.gov/ooh/transportation-and-material-moving/heavy-and-tractor-trailer-truck-drivers.htm). New York to Los Angeles can be done for $858.75, but it takes 14 stops. Use `stop_cost=0` if you want that one.
- **Running low.** The truck never pulls off the road with less than 25 miles of fuel. `reserve_miles=0` drives it empty.
- **Where the stations are.** The price list has no coordinates. Half of the stations are where the chains' own store lists put them. Nearly all the others are at their highway exit, or on their highway next to the town. For 95 of them I only know the town. `located` says which.
- **Stations listed twice.** 568 of them, 487 with different prices, and nothing says which price is newer. I use the average.
- **Holes in the list.** California has 8 stations, all in the far south-east. If a road has no listed station, or a hole that a full tank can't cross, the plan puts in a stop at the average price of the state and marks it `estimated`. From Los Angeles to San Diego that's about $58.
- **Short trips.** Half a tank gets the truck from New York to Philadelphia without stopping. The plan has a stop anyway, to buy back the 10 gallons it burns. Otherwise the total would be $0.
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

This is `scripts/benchmark.py` on my laptop. These five have their road in the repo, so they make no outside call. Any other trip makes one, and none when somebody asks again within a day.

On the live site a new trip takes about 70 ms, and half of that is the call for the road. That's the median of eight drives of 1,000 to 2,100 miles that nobody had asked for before. `timing` in every answer has its own numbers.

## Tests

`uv run pytest` takes half a minute and never goes online. The test I care about most makes 600 small random trips, works out every possible plan for each one, and checks that the planner finds the same cost.

I also put 104 bugs into the code, one at a time, to see if the tests notice. The first time, 27 got past them. Now each of the 104 makes a test fail.

## What it doesn't do

- OSRM's free server routes cars. It knows nothing about low bridges or weight limits.
- The prices have no date. They're the list that came with the exercise.
- There are no tolls and no fuel taxes by state.
- A detour is a straight line to the pump and back, so a station across a river looks closer than it is.

## How I used AI

Claude Code wrote most of this code. I had it read up on the problem first, and keep a map of the code so that anyone can find their way around. The first version worked, but I wasn't happy with it. So I had separate AI reviewers go through the code, the data, the API and the page. They came back with 93 findings, and working through those became a rebuild. The page was still average after that, so I threw its design and its words away and had them done again. The tests are this strict so that nobody has to take an AI's word for the total, or mine.

## Credits

Roads are from [OSRM](https://project-osrm.org) and [Valhalla](https://valhalla.github.io/valhalla/), with data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Map tiles are from [OpenFreeMap](https://openfreemap.org). [data/README.md](data/README.md) says where every file comes from.

The typeface is [Schibsted Grotesk](https://github.com/schibsted/schibsted-grotesk).

I'm Syed Hamza. [My road has a dip too](https://fuel.syedhamza.xyz/#syed), and [my site](https://syedhamza.xyz) has my email.
