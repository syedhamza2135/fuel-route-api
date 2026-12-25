"""Why the plan is what it is, in one or two plain sentences for each stop."""

from django.conf import settings

from .optimizer import Truck
from .stations import Pump

ORDINALS = {1: "second", 2: "third", 3: "fourth", 4: "fifth"}


def why_here(pump: Pump, choices: list[Pump]) -> str:
    """Compared with every listed station the truck could have reached since its last stop."""
    if not pump.listed:
        return "The price list has no stations around here, so this is the average for the state."
    within_reach = f"{len(choices)} stations within reach"
    cheaper = [other for other in choices if other.price < pump.price - 0.0005]
    if len(choices) == 1:
        return "The only listed station within reach."
    if not cheaper:
        return f"The cheapest of {within_reach}."
    if len(cheaper) in ORDINALS:
        place = f"The {ORDINALS[len(cheaper)]} cheapest of {within_reach}"
        if all(other.mile < pump.mile for other in cheaper):
            # A full tank from an earlier station runs out earlier too.
            return f"{place}, and farther along than the cheaper {_ones(cheaper)}."
        return f"{place}."
    average = sum(other.price for other in choices) / len(choices)
    under = "under" if pump.price < average else "over"
    return f"{cents(abs(average - pump.price))} {under} the average of {within_reach}."


def why_this_much(pump: Pump, after: Pump | None, reach: float, truck: Truck) -> str:
    """`after` is the next stop, and `reach` how far the truck gets on what it has bought."""
    if after is None:
        gallons = truck.at_finish / settings.MILES_PER_GALLON
        return f"Buys enough to arrive with {gallons:g} gallons left."
    saves = pump.price - after.price
    if reach < after.mile + 0.5:  # it gets there and no farther
        if saves < 0.005:
            return f"Buys just enough to reach {after.station.city}."
        return (
            f"Buys just enough to reach {after.station.city}, where it costs {cents(saves)} less."
        )
    if saves < -0.005:
        return f"Fills up, because the next stop costs {cents(-saves)} more."
    return f"Fills up to get as far as {after.station.city}."


def notes(stops, extra_miles: float, road_from: str | None) -> list[str]:
    """What the caller should know about this trip before trusting the numbers."""
    found = []
    if estimates := sum(not stop.pump.listed for stop in stops):
        which = "1 stop is an estimate" if estimates == 1 else f"{estimates} stops are estimates"
        found.append(
            f"The price list has no stations on part of this road, so {which}: any truck stop "
            "near that point, at the average listed price in its state."
        )
    if extra_miles:
        found.append(
            "The quickest road goes through Canada. This one stays in the USA, and is "
            f"{extra_miles:.0f} miles longer."
        )
    if road_from:
        found.append(
            f"The routing service is not answering. This is the road it gave on {road_from}."
        )
    return found


def cents(dollars: float) -> str:
    return f"{dollars * 100:.0f}¢"


def _ones(things) -> str:
    return "one" if len(things) == 1 else "ones"
