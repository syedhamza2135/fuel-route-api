from typing import Any
from urllib.parse import quote, urlencode

import django
from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.csp import CSP
from django.views.decorators.csp import csp_override

from ..api.problems import wrong_fields
from ..api.serializers import POLYLINE_TOLERANCE
from ..geometry import encode
from ..inputs import TripQuery
from ..names import STATES
from ..problems import TripProblem
from ..trip import Trip, TripRequest, plan_trip
from .atlas import drawing
from .headline import cheapest, headline, trouble
from .picture import picture, picture_height
from .profile import closed_road, profile
from .raw_rows import raw_list
from .story import life

EXAMPLES = [
    ("New York, NY", "Los Angeles, CA"),
    ("Dallas, TX", "Houston, TX"),
    ("Chicago, IL", "Denver, CO"),
    ("Detroit, MI", "Buffalo, NY"),
    ("Seattle, WA", "Miami, FL"),
]


def trip_page(request):
    """A trip on a map. It opens on an example, so there is something to look at right away."""
    # Links from elsewhere can have extra names in them, and an empty box means "the default".
    names = TripQuery().fields
    asked = {name: value for name, value in request.GET.items() if name in names and value != ""}
    if not {"start", "finish"} & request.GET.keys():
        asked |= dict(zip(("start", "finish"), EXAMPLES[0], strict=True))
    found = _plan(asked)
    context: dict[str, Any] = {"asked": asked, "life": life()}
    if isinstance(found, Trip):
        context |= _show(
            found, page=request.build_absolute_uri(_page_url(found.request.as_query()))
        )
        response = render(request, "planner/trip.html", context)
        response["Cache-Control"] = settings.CDN_CACHE
        return response
    context |= {
        "problem": found,
        "headline": trouble(found, asked),
        "road": closed_road(),
        "wrong": found.extra.get("field"),
        "suggestions": [
            {"name": name, "url": _page_url(asked | {found.extra["field"]: name})}
            for name in found.extra.get("suggestions", [])
        ],
        "examples": _examples(),
        "map": (country := drawing()),
        "for_scripts": {"frame": country["corners"]},
    }
    return render(request, "planner/trip.html", context, status=found.status)


@csp_override({"default-src": [CSP.NONE], "style-src": [CSP.UNSAFE_INLINE]})
def trip_image(request):
    """The trip as a picture, drawn here from state lines and the route."""
    trip = _plan(request.GET)
    if isinstance(trip, TripProblem):
        return HttpResponse(
            trip.detail, status=trip.status, content_type="text/plain; charset=utf-8"
        )
    context = {"trip": trip, **picture(trip)}
    response = render(request, "planner/picture.svg", context, content_type="image/svg+xml")
    response["Cache-Control"] = settings.CDN_CACHE
    return response


def _plan(asked) -> Trip | TripProblem:
    query = TripQuery(data=asked)
    if not query.is_valid():
        return wrong_fields(query.errors)
    try:
        return plan_trip(TripRequest(**query.validated_data))
    except TripProblem as problem:
        return problem


def _show(trip: Trip, page: str) -> dict[str, Any]:
    """Everything the page has to say about a trip. `page` is its own address, to share."""
    atlas, road = drawing(trip), profile(trip)
    options = _options(trip)
    query = "?" + urlencode(trip.request.as_query(), safe=",")
    return {
        "trip": trip,
        "map": atlas,
        "road": road,
        "headline": headline(trip),
        "dip": cheapest(trip) if trip.fuel.stops else None,
        "options": options,
        "recommended": next(option for option in options if option["option"].recommended),
        "one_more": next(
            (
                o
                for o in options
                if o["option"].stops == len(trip.fuel.stops) + 1 and o["saves"] > 0
            ),
            None,
        ),
        "careless": trip.fuel.careless
        and {"this": round(100 * trip.fuel.cost / trip.fuel.careless.cost, 1)},
        "directions": directions(trip),
        "page": page,
        "json_url": reverse("trip") + query,
        "image_url": reverse("trip-image") + query,
        "image_height": picture_height(trip),
        "raw": raw_list(),
        "django": ".".join(map(str, django.VERSION[:2])),
        "examples": _examples(without=(trip.start.name, trip.finish.name)),
        "for_scripts": _for_scripts(trip, atlas, road["for_scripts"]),
    }


def _for_scripts(trip: Trip, atlas: dict, road: dict) -> dict:
    """What the map and the drive need to know. The words on the page don't depend on it."""
    return {
        "road": road,
        "frame": atlas["corners"],
        "route": encode(trip.road.simplified(POLYLINE_TOLERANCE).points),
        "length": trip.road.length,
        "ends": [
            [spot.name, end["side"], spot.lng, spot.lat]
            for spot, end in zip((trip.start, trip.finish), atlas["ends"], strict=True)
        ],
        "states": [[STATES[code], round(start, 1)] for code, start, _ in trip.states],
        "stations": [
            [
                round(pump.price, 3),
                round(pump.mile, 1),
                pump.station.name,
                f"{pump.station.city}, {pump.station.state}",
                pump.station.lng,
                pump.station.lat,
            ]
            for pump in trip.fuel.pumps
        ],
        "stops": [
            {
                "number": stop.number,
                "at": [stop.pump.station.lng, stop.pump.station.lat],
                "name": stop.pump.station.name,
                "town": f"{stop.pump.station.city}, {stop.pump.station.state}",
                "order": stop.order,
                "listed": stop.pump.listed,
                "mile": round(stop.pump.mile, 2),
                "price": stop.pump.price,
                "gallons": stop.gallons,
                "cost": stop.cost,
                "before": round(stop.tank_before, 2),
                "after": round(stop.tank_after, 2),
            }
            for stop in trip.fuel.stops
        ],
        "dip": trip.fuel.stops.index(cheapest(trip)) if trip.fuel.stops else None,
        "saved": trip.fuel.saved,
        "gallons": trip.request.start_gallons,
        "tank": settings.TANK_MILES / settings.MILES_PER_GALLON,
        "reserve": trip.request.reserve_miles,
        "mpg": settings.MILES_PER_GALLON,
    }


def _options(trip: Trip) -> list[dict]:
    """The best plan for each number of stops, as links that ask for exactly that one."""
    query = {name: value for name, value in trip.request.as_query().items() if name != "stops"}
    return [
        {
            "option": option,
            "saves": round(trip.fuel.cost - option.cost, 2),
            "costs_more": round(option.cost - trip.fuel.cost, 2),
            "url": _page_url(query if option.recommended else query | {"stops": option.stops}),
        }
        for option in trip.fuel.options
    ]


def _examples(without: tuple[str, str] | None = None) -> list[dict]:
    return [
        {
            "name": " to ".join(end.split(",")[0] for end in ends),
            "url": _page_url(dict(zip(("start", "finish"), ends, strict=True))),
        }
        for ends in EXAMPLES
        if ends != without
    ]


def _page_url(query: dict) -> str:
    return reverse("trip-page") + "?" + urlencode(query)


def directions(trip: Trip) -> str:
    """The trip in Google Maps, by way of the fuel stops. It takes at most nine."""
    points = [
        f"{stop.pump.station.lat:.5f},{stop.pump.station.lng:.5f}" for stop in trip.fuel.stops
    ]
    return "https://www.google.com/maps/dir/?api=1&travelmode=driving&" + "&".join(
        (
            f"origin={trip.start.lat:.5f},{trip.start.lng:.5f}",
            f"destination={trip.finish.lat:.5f},{trip.finish.lng:.5f}",
            f"waypoints={quote('|'.join(points[:9]))}",
        )
    )
