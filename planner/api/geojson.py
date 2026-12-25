"""A trip as GeoJSON, which any map tool can draw. Paste it into geojson.io to see it.

The colours and symbols use Mapbox's "simplestyle" names, which geojson.io and GitHub follow.
"""

from ..trip import Trip
from .serializers import CREDITS, POLYLINE_TOLERANCE


def as_geojson(trip: Trip) -> dict:
    road = trip.road.simplified(POLYLINE_TOLERANCE)
    line = {"type": "LineString", "coordinates": road.points[:, ::-1].round(5).tolist()}
    ends = (("Start", trip.start), ("Finish", trip.finish))
    return {
        "type": "FeatureCollection",
        "features": [
            _feature(
                line,
                name=f"{trip.start.name} to {trip.finish.name}",
                miles=round(trip.road.length, 1),
                total_fuel_cost=trip.fuel.cost,
                credits=CREDITS,
                **{"stroke": "#ffd100", "stroke-width": 5},
            ),
            *(
                _feature(_point(end), name=f"{which}: {end.name}", **{"marker-color": "#111111"})
                for which, end in ends
            ),
            *(
                _feature(
                    _point(stop.pump.station),
                    name=stop.pump.station.name,
                    town=f"{stop.pump.station.city}, {stop.pump.station.state}",
                    mile=round(stop.pump.mile, 1),
                    price=round(stop.pump.price, 3),
                    gallons=stop.gallons,
                    cost=stop.cost,
                    why=stop.why,
                    **{"marker-color": "#0b5fae", "marker-symbol": str(stop.number)},
                )
                for stop in trip.fuel.stops
            ),
        ],
    }


def _feature(geometry: dict, **properties) -> dict:
    return {"type": "Feature", "geometry": geometry, "properties": properties}


def _point(place) -> dict:
    return {"type": "Point", "coordinates": [round(place.lng, 5), round(place.lat, 5)]}
