# Where the data comes from

| File | What it is | Source | Licence |
|---|---|---|---|
| `fuel-prices.csv` | The price list, exactly as it came with the exercise | The exercise | None given |
| `station_positions.csv` | Where each truck stop is, how that is known, and its street address if a store list has one | [All The Places](https://www.alltheplaces.xyz), [OpenStreetMap](https://www.openstreetmap.org/copyright), [US Census TIGER/Line 2025](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html) | ODbL, because the exits are from OpenStreetMap |
| `us_places.csv` | 35,718 towns | [US-Cities-Database](https://github.com/kelvins/US-Cities-Database), [GeoNames](https://www.geonames.org) | MIT (© 2017 Kelvin S. do Prado), CC BY 4.0 |
| `us_zips.csv` | 40,977 ZIP codes | [GeoNames](https://www.geonames.org) | CC BY 4.0 |
| `regions.npz`, `outline.json` | Which state a point is in, and the state lines on the map | US Census through [us-atlas](https://github.com/topojson/us-atlas), [Natural Earth](https://www.naturalearthdata.com) | Public domain |
| `example_roads.json` | The roads of the trips on the front page, so that those never wait for a routing service | [OSRM](https://project-osrm.org) with OpenStreetMap data | ODbL |

Everything except the price list is rebuilt by a script in `scripts/`, and each script says how to
run it. You don't need them to run the app.
