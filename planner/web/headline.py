"""The two short lines at the top of the page."""

from ..names import STATES
from ..problems import TripProblem
from ..trip import Trip

LONG_TRIP = 3  # states. From here on, the state says more than the name of a small town.


def headline(trip: Trip) -> tuple[str, str]:
    """Where the cheapest of the stops is, or why there is none."""
    if not trip.fuel.stops:
        return "Keep driving.", "The tank covers it."
    dip = cheapest(trip)
    if not dip.pump.listed:
        return "No dip here.", "The price list skips this road."
    station = dip.pump.station
    return "Buy the dip.", "It’s in {}.".format(
        STATES[station.state] if len(trip.states) >= LONG_TRIP else station.city
    )


def cheapest(trip: Trip):
    """The stop with the lowest price. A real price goes before an estimate."""
    return min(trip.fuel.stops, key=lambda stop: (not stop.pump.listed, stop.pump.price))


def trouble(problem: TripProblem, asked: dict) -> tuple[str, str]:
    """The same for a question that has no answer yet."""
    field = problem.extra.get("field", "")
    if problem.code == "ambiguous_place" and problem.extra.get("suggestions"):
        return "Which one?", f"There’s more than one {asked[field].split(',')[0].strip()}."
    if problem.code in ("place_not_found", "ambiguous_place", "outside_the_usa"):
        return "Wrong turn.", "That’s not on my map."
    if problem.status >= 500:
        return "Road closed.", "Try again in a minute."
    return "Hold on.", "That trip doesn’t work yet."
