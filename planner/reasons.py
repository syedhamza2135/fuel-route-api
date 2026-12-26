"""What to do at each stop and why, the way a co-driver would say it.

Every sentence is checked against the numbers it talks about. None of them guesses.
"""

from django.conf import settings

from .names import STATES
from .optimizer import Truck
from .stations import Pump

SAME = 0.0005  # dollars. Prices that differ by less than this are the same.
CLOSE = 0.05  # miles


def why_here(pump: Pump, choices: list[Pump], reach: float, gets_to: float, truck: Truck) -> str:
    """Compared with every listed station the truck could have stopped at instead.

    `reach` is how far it could have gone without stopping, and `gets_to` how far it gets now.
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
    if all(
        other.mile < pump.mile and full_tank_from(other, truck) < gets_to - CLOSE
        for other in cheaper
    ):
        came = "1 cheaper one came" if len(cheaper) == 1 else f"{len(cheaper)} cheaper ones came"
        here = (
            "The last station within reach"
            if choices[-1] == pump
            else f"The cheapest from here to mile {reach:,.0f}"
        )
        return f"{here}. {came} earlier, but a full tank from there doesn’t get as far."
    are = "is" if len(cheaper) == 1 else "are"
    return (
        f"{len(cheaper)} of the {len(choices)} stations within reach {are} cheaper by the gallon, "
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
        return f"{what}. It’s {cents(-more)} less {_where(after, pump)}."
    if more < 0.005:
        return f"{what}. It costs the same {_where(after, pump)}."
    if full and pump.listed and pump.price < lowest + SAME:
        return "Fill up. Nothing on this road is cheaper."
    return f"{what}. It’s {cents(more)} more {_where(after, pump)}."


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
    number = round(number, 1)
    return f"{number:g} gallon{'s' * (number != 1)}"


def cents(dollars: float) -> str:
    return f"${dollars:.2f}" if dollars > 0.995 else f"{dollars * 100:.0f}¢"
