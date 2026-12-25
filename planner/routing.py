"""A road from start to finish that stays in the USA."""

from . import internet
from .geometry import Road
from .places import Spot
from .problems import TripProblem
from .regions import miles_outside

# From Michigan to New York the quick way is through Ontario. By way of Cleveland it isn't.
AROUND_LAKE_ERIE = (41.4993, -81.6944)
SLACK = 5  # miles. A road along a border river can look like it is on the other side.


def find_road(start: Spot, finish: Spot) -> tuple[Road, float]:
    """The road, and how many miles longer it is for staying out of Canada.

    That is nearly always 0 and takes one call. Going round takes a second.
    """
    ends = (start.lat, start.lng), (finish.lat, finish.lng)
    quickest = internet.fetch_road(*ends)
    if miles_outside(quickest) <= SLACK:
        return quickest, 0
    road = internet.fetch_road(ends[0], AROUND_LAKE_ERIE, ends[1])
    if miles_outside(road) > SLACK:
        raise TripProblem(
            "leaves_the_usa", "Every road the routing service knows here goes through Canada.", 422
        )
    return road, road.length - quickest.length
