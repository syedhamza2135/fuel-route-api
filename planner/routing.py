"""A road from start to finish that stays in the USA."""

from . import clients
from .clients import Point
from .geometry import Road, miles_between
from .places import Location
from .problems import TripProblem
from .regions import points_abroad

SLACK = 5  # miles. A road along a border river can look like it is on the other side.
TOO_FAR_ROUND = 500  # miles

# The quick way from Michigan to New York is through Ontario. By way of Cleveland it isn't. There
# are four parts of the border where that happens, told apart by how far west the middle of the
# Canadian stretch is. Each has one place to go by instead.
WAYS_ROUND: tuple[tuple[float, float, Point | None], ...] = (
    (-122.0, -116.0, (47.4235, -120.3103)),  # Wenatchee, WA, south of the mountains
    (-93.0, -74.0, (41.4993, -81.6944)),  # Cleveland, OH, south of Lake Erie
    (-74.0, -70.5, (44.4193, -72.0151)),  # St. Johnsbury, VT
    (-70.5, -66.0, None),  # Inside Maine no single town will do, but truck routing stays there.
)


def find_road(start: Location, finish: Location) -> tuple[Road, list[str]]:
    """The road, and what there is to say about it.

    Nearly every trip takes one call. Going round Canada takes a second.
    """
    ends = (start.lat, start.lng), (finish.lat, finish.lng)
    if miles_between(*ends) < 0.5:
        raise clients.too_short()  # nobody has to be asked about that
    quickest = clients.fetch_road(*ends)
    abroad = points_abroad(quickest)
    if len(abroad) <= SLACK:
        return quickest, []

    road = _way_round(*ends, middle=abroad[:, 1].mean())
    longer = road.length - quickest.length if road else 0
    if road and longer <= TOO_FAR_ROUND and len(points_abroad(road)) <= SLACK:
        note = "The quickest road goes through Canada. This one stays in the USA"
        return road, [f"{note} and is {longer:.0f} miles longer." if longer >= 1 else f"{note}."]
    return quickest, [
        f"This road goes through Canada for {len(abroad)} miles. No good road was found that "
        "stays in the USA."
    ]


def _way_round(start: Point, finish: Point, middle: float) -> Road | None:
    for west, east, town in WAYS_ROUND:
        if west <= middle < east:
            try:
                if town:
                    return clients.fetch_road(start, town, finish)
                return clients.fetch_truck_road(start, finish)
            except TripProblem:
                return None  # The quickest road is still an answer.
    return None
