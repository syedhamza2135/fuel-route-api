"""The road straightened out: every station's price by the mile, and the fuel in the tank below.

Everything is in percent of the chart, so the browser can stretch it to any width.
"""

from django.conf import settings

STEPS = (0.1, 0.25, 0.5, 1.0)  # dollars between grid lines
MILE_STEPS = (25, 50, 100, 200, 500)


def chart(trip) -> dict:
    length = trip.road.length
    # Without a listed station near the road there is nothing to compare, so the stops that the
    # planner made up stand in a row, over the tank.
    bare = not trip.fuel.pumps
    prices = [0.0, 1.0] if bare else [pump.price for pump in trip.fuel.pumps]
    prices += [stop.pump.price for stop in trip.fuel.stops if not bare]
    step = next(s for s in STEPS if (max(prices) - min(prices)) / s <= 5 or s == STEPS[-1])
    low = (min(prices) // step - 0.15) * step
    high = (max(prices) // step + 1) * step

    def across(mile):
        return round(100 * mile / length, 2)

    def up(price):
        return 50 if bare else round(100 * (price - low) / (high - low), 2)

    tank = settings.TANK_MILES / settings.MILES_PER_GALLON
    levels = [(0, trip.request.start_gallons)]
    for stop in trip.fuel.stops:
        levels += [(stop.pump.mile, stop.tank_before), (stop.pump.mile, stop.tank_after)]
    levels.append((length, levels[-1][1] - (length - levels[-1][0]) / settings.MILES_PER_GALLON))
    fuel = "L".join(f"{across(mile)} {100 - 100 * gallons / tank:.1f}" for mile, gallons in levels)

    every = next((m for m in MILE_STEPS if length / m <= 7), MILE_STEPS[-1])
    count = int((high - low) / step)
    return {
        "bare": bare,
        # A line of no length with round ends is a dot, and it stays round when stretched.
        "dots": "".join(f"M{across(p.mile)} {100 - up(p.price):.1f}h0" for p in trip.fuel.pumps),
        "prices": [
            {"dollars": price, "up": up(price)}
            for price in ((low + 0.15 * step) + step * i for i in range(count + 1))
            if up(price) <= 100 and not bare
        ],
        "states": [
            {"code": code, "left": across(start), "width": across(end - start)}
            for code, start, end in trip.states
        ],
        "miles": [
            {"mile": mile, "left": across(mile)}
            for mile in range(0, int(length), every)
            if length - mile > every / 3
        ],
        "stops": [
            {
                "stop": stop,
                "left": across(stop.pump.mile),
                "up": up(stop.pump.price),
                "from": across(stop.choices[0].mile if stop.choices else stop.pump.mile),
                "to": across(min(stop.reach, length)),
            }
            for stop in trip.fuel.stops
        ],
        "fuel": f"M{fuel}L100 100L0 100Z",
        "level": f"M{fuel}",
        "stations": [
            [
                across(p.mile),
                up(p.price),
                round(p.price, 3),
                round(p.mile),
                p.station.name,
                f"{p.station.city}, {p.station.state}",
                p.station.lng,
                p.station.lat,
            ]
            for p in trip.fuel.pumps
        ],
    }
