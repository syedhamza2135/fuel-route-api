"""Plan one trip from start to finish. This is the whole flow in one place."""

from time import perf_counter

from django.conf import settings

from .errors import TripError
from .external import fetch_route
from .geo import decode_polyline, mile_markers
from .matching import all_stations, stations_near, unlisted_stops
from .optimizer import cheapest_plan
from .places import find_place

UNLISTED_PENALTY = 1000  # dollars, so a stop without a listed price is always the last resort


def plan_trip(start_text, finish_text, start_full=False, stop_cost=None):
    began = perf_counter()
    if not all_stations()[0]:
        all_stations.cache_clear()  # look again next time, the prices may be loaded by then
        raise TripError("No fuel prices loaded yet. Run: python manage.py load_stations", 503)

    start, calls_for_start = find_place(start_text)
    finish, calls_for_finish = find_place(finish_text)
    route, calls_for_route = fetch_route(start, finish)

    trip_miles = round(route["miles"])
    if trip_miles < 1:
        raise TripError("Start and finish are less than a mile apart.")

    markers = mile_markers(decode_polyline(route["polyline"]), route["miles"])
    stop_cost = settings.STOP_COST if stop_cost is None else stop_cost
    fuel = _plan_fuel(markers, trip_miles, start_full, stop_cost)

    return {
        "start": {"name": start.name, "lat": start.lat, "lng": start.lng},
        "finish": {"name": finish.name, "lat": finish.lat, "lng": finish.lng},
        "distance_miles": round(route["miles"], 1),
        **fuel,
        "route_polyline": route["polyline"],
        "timing": {
            "outside_api_calls": calls_for_start + calls_for_finish + calls_for_route,
            "took_ms": round((perf_counter() - began) * 1000),
        },
    }


def _plan_fuel(markers, trip_miles, start_full, stop_cost):
    """Use the listed stations near the road. Add stand-ins only if they are not enough."""
    for corridor in settings.CORRIDOR_MILES:
        stops = stations_near(markers, corridor)
        if fuel := _cheapest_stops(stops, trip_miles, start_full, stop_cost):
            return fuel

    # The list has a gap here that one tank can't cross. The big one is California, where
    # its 8 stations are all in the far south-east.
    stops = sorted(stops + unlisted_stops(markers), key=lambda stop: stop.mile)
    if fuel := _cheapest_stops(stops, trip_miles, start_full, stop_cost):
        return fuel
    raise TripError("The price list has no stations in this part of the country.", 422)


def _cheapest_stops(stops, trip_miles, start_full, stop_cost):
    if start_full:
        at_start, at_finish = settings.TANK_MILES, 0
    elif stops:
        # Leave with 50 miles of fuel and arrive with the same. That way the trip pays for
        # exactly the fuel it burns: total gallons = miles / 10. If the first station is too
        # far for that, leave with enough to reach it and 100 miles more.
        first = stops[0].mile
        reserve = settings.RESERVE_MILES
        if first > reserve - settings.LEAST_TO_STOP_MILES:
            reserve = first + 2 * settings.RESERVE_MILES
        at_start = at_finish = min(reserve, settings.TANK_MILES)
    else:
        return None

    costs = [float(stop.station.price) / settings.MILES_PER_GALLON for stop in stops]
    plan = cheapest_plan(
        miles=[stop.mile for stop in stops],
        costs=costs,
        trip_miles=trip_miles,
        tank=settings.TANK_MILES,
        fuel_at_start=at_start,
        fuel_at_finish=at_finish,
        # A stop also burns fuel getting to the pump and back.
        stop_costs=[
            stop_cost + 2 * stop.miles_off_route * cost + (0 if stop.listed else UNLISTED_PENALTY)
            for stop, cost in zip(stops, costs, strict=True)
        ],
        least_to_stop=settings.LEAST_TO_STOP_MILES,
        least_to_buy=min(settings.LEAST_TO_BUY_MILES, trip_miles),
    )
    if plan is None:
        return None
    return _describe(stops, plan, at_start, at_finish, stop_cost)


def _describe(stops, plan, at_start, at_finish, stop_cost):
    mpg = settings.MILES_PER_GALLON
    fuel, here = at_start, 0
    fuel_stops = []
    for number, (index, bought) in enumerate(plan, start=1):
        station, mile, off_route, listed = stops[index]
        fuel -= mile - here
        here = mile
        gallons, price = bought / mpg, float(station.price)
        fuel_stops.append(
            {
                "stop": number,
                "mile": mile,
                "listed": listed,
                "name": station.name,
                "address": station.address,
                "city": station.city,
                "state": station.state,
                "lat": station.lat,
                "lng": station.lng,
                "miles_off_route": round(off_route, 1),
                "price_per_gallon": price,
                "gallons": round(gallons, 1),
                "cost": round(gallons * price, 2),
                "tank_on_arrival_gallons": round(fuel / mpg, 1),
                "tank_on_departure_gallons": round((fuel + bought) / mpg, 1),
            }
        )
        fuel += bought

    gallons = sum(bought for _, bought in plan) / mpg
    total = round(sum(stop["cost"] for stop in fuel_stops), 2)
    prices = [float(stop.station.price) for stop in stops if stop.listed]
    usual_price = sum(prices) / len(prices) if prices else None
    unlisted = sum(not stop["listed"] for stop in fuel_stops)
    return {
        "total_fuel_cost": total,
        "total_gallons": round(gallons, 1),
        "average_price_paid": round(total / gallons, 3) if gallons else None,
        "average_price_on_route": round(usual_price, 3) if prices else None,
        "saved_vs_average_price": round(gallons * usual_price - total, 2) if prices else None,
        "note": _note(unlisted) if unlisted else None,
        "fuel_stops": fuel_stops,
        "assumptions": {
            "tank_miles": settings.TANK_MILES,
            "miles_per_gallon": mpg,
            "fuel_at_start_miles": at_start,
            "fuel_at_finish_miles": at_finish,
            "least_fuel_left_at_a_stop_miles": settings.LEAST_TO_STOP_MILES,
            "least_fuel_bought_at_a_stop_miles": settings.LEAST_TO_BUY_MILES,
            "stop_cost_dollars": stop_cost,
            "stations_considered": len(prices),
        },
    }


def _note(unlisted):
    stops = "1 stop is an estimate" if unlisted == 1 else f"{unlisted} stops are estimates"
    return (
        f"The price list has no stations on part of this route, so {stops}: "
        "any truck stop near that point, at the average listed price in its state."
    )
