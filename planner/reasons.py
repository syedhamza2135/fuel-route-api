"""What to do at each stop and why, the way a co-driver would say it.

Every sentence is checked against the numbers it talks about. None of them guesses.
"""

from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.contrib.humanize.templatetags.humanize import apnumber

from .names import STATES
from .optimizer import Truck
from .stations import Pump

SAME = 0.0005  # dollars. Prices that differ by less than this are the same.
CLOSE = 0.05  # miles


def why_here(
    pump: Pump, choices: list[Pump], after: Pump | None, gets_to: float, goal: float, truck: Truck
) -> str:
    """Compared with every listed station the truck could have stopped at instead.

    `gets_to` is how far it gets with what it buys here. `goal` is the mile that it has to reach,
    which is where `after` is, the next stop, or the finish if this is the last one.
    """
    if not pump.listed:
        return (
            "The price list has no stations around here. This is the average listed price in "
            f"{STATES[pump.station.state]}."
        )
    if len(choices) == 1:
        return "The only listed station within reach."
    cheaper = [other for other in choices if other.price < pump.price - SAME]
    if not cheaper:
        return f"The cheapest of {len(choices)} stations within reach."
    number, are = str(apnumber(len(cheaper))).capitalize(), "is" if len(cheaper) == 1 else "are"
    farthest = max(full_tank_from(other, truck) for other in cheaper)
    if all(other.mile < pump.mile for other in cheaper) and farthest < gets_to - CLOSE:
        stations = "station" if len(cheaper) == 1 else "stations"
        if farthest < goal - CLOSE:
            but = f"too far from the {'next stop' if after else 'finish'}"
        elif after:
            but = "a tank filled here lasts longer"
        else:
            left = gallons(truck.at_finish / settings.MILES_PER_GALLON)
            but = f"you’d arrive with less than {left}"
        return f"{number} earlier {stations} {are} cheaper, but {but}."
    return (
        f"{number} of the {len(choices)} stations within reach {are} cheaper by the gallon, "
        "but stopping here gives the lowest total."
    )


def order(
    pump: Pump, buys: float, after: Pump | None, gets_to: float, truck: Truck, lowest: float
) -> str:
    """How much to buy here. `after` is the next stop, `lowest` the best price on the road."""
    full = gets_to > full_tank_from(pump, truck) - CLOSE
    few = "only " if buys * settings.MILES_PER_GALLON < settings.TANK_MILES / 2 else ""
    what = "Fill up" if full else f"Buy {gallons(buys)}"
    if after is None:
        left = gallons(truck.at_finish / settings.MILES_PER_GALLON)
        return f"{what}. You’ll arrive with {left} left."

    more = after.price - pump.price
    if more <= -0.005:
        just_enough = after.mile + max(after.detour - truck.reserve, 0)
        what = f"Buy {few}{gallons(buys)}" if gets_to < just_enough + CLOSE and not full else what
        return f"{what}. Fuel is {cents(-more)} cheaper {_where(after, pump)}."
    if more < 0.005:
        return f"{what}. Fuel costs the same {_where(after, pump)}."
    if full and pump.listed and pump.price < lowest + SAME:
        return "Fill up. Nothing on this road is cheaper."
    return f"{what}. Fuel costs {cents(more)} more {_where(after, pump)}."


def _where(there: Pump, here: Pump) -> str:
    """The next stop. "It's cheaper in Reno" makes no sense for two stops in Reno."""
    station, state = there.station, there.station.state
    if state != here.station.state:
        return f"in {station.city}, {STATES[state]}"
    return f"at {station.name}" if station.city == here.station.city else f"in {station.city}"


def full_tank_from(pump: Pump, truck: Truck) -> float:
    """The mile where a tank filled at this pump is down to its reserve."""
    return pump.mile + truck.tank - truck.reserve - pump.detour


def gallons(number: float) -> str:
    """Rounded like the page does it. Python's own round() makes 36.1 of 36.15."""
    number = float(Decimal(str(number)).quantize(Decimal("0.1"), ROUND_HALF_UP))
    return f"{number:g} gallon{'s' * (number != 1)}"


def cents(dollars: float) -> str:
    return f"${dollars:.2f}" if dollars > 0.995 else f"{dollars * 100:.0f}¢"
