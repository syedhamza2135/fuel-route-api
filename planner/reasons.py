"""Why the plan is what it is, in one or two plain sentences for each stop.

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


def why_this_much(pump: Pump, after: Pump | None, gets_to: float, truck: Truck) -> str:
    """`after` is the next stop."""
    if after is None:
        return f"Buys enough to arrive with {gallons(truck.at_finish / settings.MILES_PER_GALLON)}."

    # "Just enough to reach Reno" makes no sense for two stops in Reno.
    same_town = (after.station.city, after.station.state) == (pump.station.city, pump.station.state)
    where = after.station.name if same_town else after.station.city
    saves = pump.price - after.price
    just_enough = after.mile + max(after.detour - truck.reserve, 0)
    if gets_to < just_enough + CLOSE:
        if saves < 0.005:
            return f"Buys just enough to reach {where}."
        return f"Buys just enough to reach {where}, where it costs {cents(saves)} less."
    if gets_to > full_tank_from(pump, truck) - CLOSE:
        if saves < -0.005:
            return f"Fills up, because the next stop costs {cents(-saves)} more."
        return f"Fills up to get as far as {where}."
    return f"Buys enough to reach {where}, which charges the same."


def full_tank_from(pump: Pump, truck: Truck) -> float:
    """The mile where a tank filled at this pump is down to its reserve."""
    return pump.mile + truck.tank - truck.reserve - pump.detour


def gallons(number: float) -> str:
    number = round(number, 1)
    return f"{number:g} gallon{'s' * (number != 1)}"


def cents(dollars: float) -> str:
    return f"${dollars:.2f}" if dollars > 0.995 else f"{dollars * 100:.0f}¢"
