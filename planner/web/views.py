from urllib.parse import quote, urlencode

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse

from ..api.serializers import TripQuery
from ..api.views import FOR_THE_CDN, how_long_to_keep
from ..geometry import encode
from ..names import STATES
from ..problems import TripProblem
from ..trip import Ask, Trip, plan_trip
from .atlas import drawing
from .chart import chart
from .driver import DRIVER, LOG, grid

EXAMPLES = [
    ("New York, NY", "Los Angeles, CA"),
    ("Dallas, TX", "Houston, TX"),
    ("Chicago, IL", "Denver, CO"),
    ("Detroit, MI", "Buffalo, NY"),
    ("Seattle, WA", "Miami, FL"),
]


def trip_page(request):
    """A trip on a map. It opens on an example, so there is something to look at right away."""
    asked = request.GET if request.GET else dict(zip(("start", "finish"), EXAMPLES[0], strict=True))
    found = _plan(asked)
    trip, problem = (found, None) if isinstance(found, Trip) else (None, found)
    context = {
        "asked": asked,
        "trip": trip,
        "problem": problem,
        "examples": [
            {"name": " to ".join(end.split(",")[0] for end in ends), "url": trip_url(Ask(*ends))}
            for ends in EXAMPLES
        ],
        "map": (picture := drawing(trip)),
        "for_scripts": {"frame": picture["corners"]},
    }
    if trip:
        context |= {
            "chart": (drawn := chart(trip)),
            "options": _options(trip),
            "directions": directions(trip),
            "json_url": reverse("trip") + "?" + urlencode(trip.ask.as_query()),
            "for_scripts": _for_scripts(trip, picture, drawn.get("stations", [])),
        }
    response = render(
        request, "planner/trip.html", context, status=problem.status if problem else 200
    )
    if trip:
        response["Cache-Control"] = how_long_to_keep(trip)
    return response


def trip_image(request):
    """The same map as a picture, drawn here from state lines and the route."""
    trip = _plan(request.GET)
    if isinstance(trip, TripProblem):
        return HttpResponse(trip.detail, status=trip.status, content_type="text/plain")
    context = {"trip": trip, "map": drawing(trip, caption=58), "alone": True}
    response = render(request, "planner/map.svg", context, content_type="image/svg+xml")
    response["Cache-Control"] = how_long_to_keep(trip)
    return response


def driver_page(request):
    context = {"driver": DRIVER, "log": LOG, "grid": grid()}
    response = render(request, "planner/driver.html", context)
    response["Cache-Control"] = FOR_THE_CDN
    return response


def _plan(asked) -> Trip | TripProblem:
    # An empty box in the form means "the default", not "nothing".
    query = TripQuery(data={name: value for name, value in asked.items() if value != ""})
    if not query.is_valid():
        name, messages = next(iter(query.errors.items()))
        missing = messages[0].code == "required"
        detail = f"Where does the trip {name}?" if missing else str(messages[0])
        return TripProblem("check_these_fields", detail, field=name)
    try:
        return plan_trip(Ask(**query.validated_data))
    except TripProblem as problem:
        return problem


def _for_scripts(trip: Trip, picture: dict, stations: list) -> dict:
    """What the map and the drive need to know. The words on the page don't depend on it."""
    return {
        "frame": picture["corners"],
        "route": encode(trip.road.points),
        "length": trip.road.length,
        "ends": [
            [spot.name, end["side"], spot.lng, spot.lat]
            for spot, end in zip((trip.start, trip.finish), picture["ends"], strict=True)
        ],
        "states": [[STATES[code], round(start, 1)] for code, start, _ in trip.states],
        "stations": stations,
        "stops": [
            {
                "number": stop.number,
                "at": [stop.pump.station.lng, stop.pump.station.lat],
                "town": f"{stop.pump.station.city}, {stop.pump.station.state}",
                "mile": round(stop.pump.mile, 2),
                "before": round(stop.tank_before, 2),
                "after": round(stop.tank_after, 2),
                "cost": stop.cost,
            }
            for stop in trip.stops
        ],
        "gallons": trip.ask.start_gallons,
        "tank": settings.TANK_MILES / settings.MILES_PER_GALLON,
        "reserve": settings.RESERVE_MILES,
        "mpg": settings.MILES_PER_GALLON,
    }


def _options(trip: Trip) -> list[dict]:
    """The best plan for each number of stops, as links that ask for exactly that one."""
    ask = trip.ask.as_query()
    return [
        {
            "stops": plan.stops,
            "cost": plan.cost,
            "chosen": plan.stops == len(trip.stops),
            "saves": round(trip.cost - plan.cost, 2),
            "costs_more": round(plan.cost - trip.cost, 2),
            "url": reverse("trip-page")
            + "?"
            + urlencode(ask | {"max_stops": plan.stops, "stop_cost": 0}),
        }
        for plan in trip.options
    ]


def trip_url(ask: Ask) -> str:
    return reverse("trip-page") + "?" + urlencode(ask.as_query())


def directions(trip: Trip) -> str:
    """The trip in Google Maps, by way of the fuel stops. It takes at most nine."""
    points = [f"{stop.pump.station.lat:.5f},{stop.pump.station.lng:.5f}" for stop in trip.stops]
    return "https://www.google.com/maps/dir/?api=1&travelmode=driving&" + "&".join(
        (
            f"origin={trip.start.lat:.5f},{trip.start.lng:.5f}",
            f"destination={trip.finish.lat:.5f},{trip.finish.lng:.5f}",
            f"waypoints={quote('|'.join(points[:9]))}",
        )
    )
