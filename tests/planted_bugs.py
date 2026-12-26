"""Bugs to put into the code, one at a time, to see if the tests notice.

`scripts/plant_bugs.py` does it, in a copy of the code. Each bug is something that could have gone
wrong here: what happens then, the code as it is, and the code with the bug in it.
"""

BUGS = {
    "planner/optimizer.py": {
        "The way back from a pump is free": (
            "fee=2 * detour * per_mile + penalty",
            "fee=detour * per_mile + penalty",
        ),
        "An estimated stop is as good as a listed one": (
            "fee=2 * detour * per_mile + penalty",
            "fee=2 * detour * per_mile",
        ),
        "It takes no fuel to get from the road to a pump": (
            "np.round(miles + np.maximum(detour - truck.reserve, 0), 6)",
            "np.round(miles, 6)",
        ),
        "A tank is still full when the truck is back on the road": (
            "truck.tank - truck.reserve - detour, 6)",
            "truck.tank - truck.reserve, 6)",
        ),
        "The reserve has to be on top of the fuel at the finish": (
            "self.goal = round(trip + truck.at_finish - truck.reserve, 6)",
            "self.goal = round(trip + truck.at_finish, 6)",
        ),
        "It offers more stops that save nothing": (
            "if cost < least - 1e-6:",
            "if cost <= least + 0.5:",
        ),
        "The careless driver stops at the wrong station": (
            "ahead[self.full[ahead].argmax()]",
            "ahead[self.need[ahead].argmax()]",
        ),
        "The second choice has one stop more": (
            "there = _Table(self._line, stops=plan.stops, keep=stations)",
            "there = _Table(self._line, stops=plan.stops + 1, keep=stations)",
        ),
        "A station at the very end of the range is out of reach": (
            "self.full = np.round(miles + truck.tank - truck.reserve - detour, 6)",
            "self.full = miles + truck.tank - truck.reserve - detour",
        ),
    },
    "planner/fuel.py": {
        "The recommended plan doesn't care what a stop costs": (
            "costs[i] + stop_cost * plans[i].stops)",
            "costs[i])",
        ),
        "Nobody pays for the fuel to a pump and back": (
            "round((bought + 2 * pump.detour) / settings.MILES_PER_GALLON, 2)",
            "round(bought / settings.MILES_PER_GALLON, 2)",
        ),
        "It compares listed prices with estimates": (
            "if plan.stops and len(pumps) == len(listed)",
            "if plan.stops",
        ),
        "The usual price is the highest one": (
            "return mean(pump.price for pump in self.pumps)",
            "return max(pump.price for pump in self.pumps)",
        ),
        "What a plan saves is what it wastes": (
            "round(self.careless.cost - self.cost, 2)",
            "round(self.cost - self.careless.cost, 2)",
        ),
        "It arrives with too much when it never stopped": (
            "arrives_with=(truck.at_finish if plan.stops else truck.at_start - road.length)",
            "arrives_with=(truck.at_finish)",
        ),
        "It says to start with a little less fuel than it takes": (
            "least = _tenths(ceil, solver.need[first] + truck.reserve)",
            "least = _tenths(floor, solver.need[first] + truck.reserve)",
        ),
        "It uses estimates where it doesn't have to": (
            "if estimates[i] == min(estimates) and (not",
            "if (not",
        ),
        "The second choice looks free": (
            "costs_more=max(round(_cost(other, pumps) - _cost(plan, pumps), 2), 0)",
            "costs_more=0.0",
        ),
        "The whole bill is an estimate": (
            "return round(sum(stop.cost for stop in self.stops if not stop.pump.listed), 2)",
            "return self.cost",
        ),
        "A trip without stops has a note about more than 0 stops": (
            "if stops and not has:",
            "if False:",
        ),
        "It counts stations that are out of reach": (
            "if pumps[i].listed and solver.need[i] <= reach + 1e-6",
            "if pumps[i].listed and solver.need[i] <= reach + 30",
        ),
        "It recommends whatever was asked for": (
            "Option(plans[i].stops, costs[i], i == chosen, i == recommended)",
            "Option(plans[i].stops, costs[i], i == chosen, i == chosen)",
        ),
        "The cheapest plan is not among the options": (
            "solver.for_each_count(solver.best().stops)",
            "solver.for_each_count(max(solver.best().stops - 5, 1))",
        ),
        "A stop only has to get the truck to the finish": (
            "goal = length if then is None else solver.need[then]",
            "goal = length",
        ),
        "It leaves out why there is a stop at all": (
            "if settle and could_drive_on and truck.at_finish == truck.at_start:",
            "if False:",
        ),
    },
    "planner/reasons.py": {
        "Dearer stations count as cheaper": (
            "if other.price < pump.price - SAME]",
            "if other.price > pump.price + SAME]",
        ),
        "The next stop is cheaper, and it says dearer": (
            "Fuel is {cents(-more)} cheaper",
            "Fuel is {cents(-more)} dearer",
        ),
        "The next stop costs more, and it says less": (
            "Fuel costs {cents(more)} more",
            "Fuel costs {cents(more)} less",
        ),
        "It always says only": (
            'few = "only " if buys * settings.MILES_PER_GALLON < settings.TANK_MILES / 2 else ""',
            'few = "only "',
        ),
        "It says only when that is more than enough": (
            "if gets_to < just_enough + CLOSE and not full else what",
            "if not full else what",
        ),
        "Every full tank is the cheapest on the road": (
            "if full and pump.listed and pump.price < lowest + SAME:",
            "if full and pump.listed:",
        ),
        "It arrives with what it buys at the last stop": (
            "with {left} left.",
            "with {gallons(buys)} left.",
        ),
        "It warns of a tank that is too full": (
            "less than {left}",
            "less than {gallons(settings.TANK_MILES)}",
        ),
        "It never says to fill up": (
            "full = gets_to > full_tank_from(pump, truck) - CLOSE",
            "full = False",
        ),
        "The next stop is in the town where the truck is now": (
            'else f"in {station.city}"',
            'else f"in {here.station.city}"',
        ),
        "It says how many stations there are, and not how many are cheaper": (
            "str(apnumber(len(cheaper))).capitalize()",
            "str(apnumber(len(choices))).capitalize()",
        ),
        "The finish and the next stop are mixed up": (
            "{'next stop' if after else 'finish'}",
            "{'finish' if after else 'next stop'}",
        ),
        "It says that a full tank is not enough when it is": (
            "if farthest < goal - CLOSE",
            "if farthest < goal + 100",
        ),
        "It calls stations further on earlier ones": (
            "if all(other.mile < pump.mile for other in cheaper)",
            "if any(other.mile < pump.mile for other in cheaper)",
        ),
        "36.15 gallons are 36.1 here and 36.2 on the page": (
            'Decimal("0.1"), ROUND_HALF_UP)',
            'Decimal("0.1"))',
        ),
    },
    "planner/stations.py": {
        "An estimate has the average price of the whole country": (
            "price=averages[state := states[bisect_left(ends, mile)][0]],",
            "price=(sum(averages.values()) / len(averages) if (state := states[bisect_left(ends, "
            "mile)][0]) else 0),",
        ),
        "It takes a longer hole in the price list than a truck can cross": (
            "HOLE = 120",
            "HOLE = 470",
        ),
        "A pump can stand in the middle of the road": (
            "detour=max(float(distance[i]), CLOSEST)",
            "detour=float(distance[i])",
        ),
        "It looks for stations twice as far from the road": (
            "min(settings.MAX_DETOUR_MILES, road",
            "min(settings.MAX_DETOUR_MILES * 2, road",
        ),
        "The stations are in no order": (
            'near = near[np.argsort(mile[near], kind="stable")]',
            "near = near[::-1]",
        ),
    },
    "planner/routing.py": {
        "It drives through Canada and doesn't say so": (
            "if len(abroad) <= SLACK:",
            "if len(abroad) <= 500:",
        ),
        "It takes any way round Canada, however long": (
            "if road and longer <= TOO_FAR_ROUND and len(points_abroad(road)) <= SLACK:",
            "if road:",
        ),
        "A trip inside Maine goes through Canada": (
            "return clients.fetch_truck_road(start, finish)",
            "return clients.fetch_road(start, finish)",
        ),
        "It asks a server for a road down the street": (
            "if miles_between(*ends) < 0.5:",
            "if False:",
        ),
    },
    "planner/clients.py": {
        "It keeps asking a server that is down": (
            'cache.set(f"down:{server}", True, timeout=LEFT_ALONE)',
            "pass",
        ),
        "It asks more often than the free servers allow": (
            "return cache.incr(key) > A_MINUTE",
            "return False",
        ),
        "A server's error page is an answer": (
            "if response.status <= 400:",
            "if response.status <= 599:",
        ),
        "Latitude and longitude are swapped for OSRM": (
            'path = ";".join(f"{lng:.5f},{lat:.5f}" for lat, lng in stops)',
            'path = ";".join(f"{lat:.5f},{lng:.5f}" for lat, lng in stops)',
        ),
        "Two trips that start near each other get the same road": (
            'return "road:" + ";".join(f"{lat:.5f},{lng:.5f}" for lat, lng in stops)',
            'return "road:" + ";".join(f"{lat:.0f},{lng:.0f}" for lat, lng in stops)',
        ),
        "It never remembers a road": (
            "    cache.set(key, road)\n    return road\n\n\ndef fetch_truck_road",
            "    return road\n\n\ndef fetch_truck_road",
        ),
        "A visitor can wait for minutes": (
            "ALL_TOGETHER = 8",
            "ALL_TOGETHER = 800",
        ),
        "Kilometres are miles": (
            "METRES_PER_MILE = 1609.344",
            "METRES_PER_MILE = 1000",
        ),
        "One failed address lookup is remembered as an empty answer": (
            "        if hits is None:\n            raise TripProblem(\n"
            '                "address_lookup_unavailable"',
            "        if hits is None:\n            cache.set(key, [])\n"
            "            raise TripProblem(\n"
            '                "address_lookup_unavailable"',
        ),
    },
    "planner/places.py": {
        "The biggest town of a name wins, even by one person": (
            "CLEARLY_BIGGEST = 5",
            "CLEARLY_BIGGEST = 1",
        ),
        "Any address will do": (
            "if typed <= address_words(hit.known)]",
            "if True]",
        ),
        "It tries to drive to Alaska": (
            'if place.state in ("AK", "HI"):',
            "if False:",
        ),
        "It doesn't see that the ZIP code is in another state": (
            "if found and state in (None, found.state):",
            "if found:",
        ),
        "Two buildings 1,000 miles apart are one place": (
            "SAME_PLACE = 30",
            "SAME_PLACE = 5000",
        ),
        "It suggests the smallest towns first": (
            'towns.order_by("-population", "key", "state")',
            'towns.order_by("key", "state")',
        ),
        "A trip can start in the ocean": (
            "    if not in_the_lower_48(lat, lng):\n        raise _outside(name)",
            "    pass",
        ),
    },
    "planner/geometry.py": {
        "A station is measured from the next bend in the road": (
            "share = np.minimum(np.maximum(share, 0), 1)",
            "share = np.round(np.minimum(np.maximum(share, 0), 1))",
        ),
        "A station has the mile of the bend before it": (
            "mile[near] = self.miles[best] + share[closer] * step",
            "mile[near] = self.miles[best]",
        ),
        "It trusts its own length and not the one from the map": (
            "miles * (length / miles[-1]) if miles[-1] else miles",
            "miles",
        ),
        "It straightens the road too much": (
            "share *= tolerance / share.sum()",
            "share *= 3 * tolerance / share.sum()",
        ),
    },
    "planner/regions.py": {
        "A road along a river hops from state to state": (
            "shortest: float = 3)",
            "shortest: float = 0)",
        ),
        "Mexico is in the USA": (
            'region in ("Canada", "Mexico")',
            'region == "Canada"',
        ),
        "There are gaps between the states": (
            "(a[2] + b[1]) / 2 for a, b",
            "a[2] for a, b",
        ),
    },
    "planner/management/commands/load_data.py": {
        "Every price is a dollar too high": (
            'dollars = [Decimal(row["Retail Price"]) for row in rows]',
            'dollars = [Decimal(row["Retail Price"]) + 1 for row in rows]',
        ),
        "A station with four prices gets the highest": (
            "price=float(round(mean(dollars), 3))",
            "price=float(round(max(dollars), 3))",
        ),
        "It claims to know where every station is": (
            'located=spot["located"] if spot else Station.Located.TOWN',
            'located="store"',
        ),
        "The streets are lost": (
            'street=spot["street"] if spot else ""',
            'street=""',
        ),
    },
    "planner/trip.py": {
        "It insists on fuel at the finish that nobody asked for": (
            "settle=request.finish_gallons is None",
            "settle=False",
        ),
        "It arrives with less than was asked for": (
            "settle=request.finish_gallons is None",
            "settle=True",
        ),
        "The total pays for every mile, even if half the fuel was in the tank": (
            "self.request.start_gallons) < 0.05",
            "self.request.start_gallons) < 50",
        ),
        "It blames the start for a wrong finish": (
            'problem.extra["field"] = end',
            'problem.extra["field"] = "start"',
        ),
        "It doesn't say how it read an address": (
            "notes=[*start.notes, *finish.notes, *notes, *fuel.notes]",
            "notes=[*notes, *fuel.notes]",
        ),
    },
    "planner/inputs.py": {
        "The tank can start below the reserve": (
            "if values.get(name, reserve) < reserve:",
            "if False:",
        ),
        "Two starts, and it takes one of them": (
            "elif isinstance(data, MultiValueDict) and len(data.getlist(name)) > 1:",
            "elif False:",
        ),
        "There is no reserve unless somebody asks for it": (
            "        default=settings.RESERVE_MILES,",
            "        default=0,",
        ),
    },
    "planner/names.py": {
        "LA is Louisiana": (
            '"LA": ("Los Angeles", "CA"), ',
            "",
        ),
        "St. Louis is not Saint Louis": (
            '"ST": "SAINT", "STE"',
            '"STE"',
        ),
    },
    "planner/api/views.py": {
        "Typing a town uses up the trips": (
            'throttle_scope = "places"',
            'throttle_scope = "trips"',
        ),
        "The health check says that all is well when it isn't": (
            "return JsonResponse(problem.as_dict(), status=problem.status, "
            "content_type=PROBLEM_JSON)",
            "return JsonResponse(problem.as_dict(), status=200, content_type=PROBLEM_JSON)",
        ),
        "No answer is kept by the CDN": (
            '        answer["Cache-Control"] = settings.CDN_CACHE\n',
            "",
        ),
        "A request can be 16 MB": (
            "BIGGEST_BODY = 16 * 1024",
            "BIGGEST_BODY = 16 * 1024 * 1024",
        ),
        "Other people's servers take no time": (
            "outside = sum(ms for _, ms in trip.calls)",
            "outside = 0",
        ),
    },
    "planner/api/problems.py": {
        "It doesn't say when to try again": (
            '{"Retry-After": "30"} if error.status == 503 else {}',
            "{}",
        ),
        "Two wrong fields, and it names one": (
            "invalid_fields=found if len(found) > 1 else None",
            "invalid_fields=None",
        ),
    },
    "planner/api/geojson.py": {
        "The road in the GeoJSON is somewhere in Antarctica": (
            "road.points[:, ::-1].round(5)",
            "road.points.round(5)",
        ),
        "The start in the GeoJSON is somewhere in Antarctica": (
            "[round(place.lng, 5), round(place.lat, 5)]",
            "[round(place.lat, 5), round(place.lng, 5)]",
        ),
    },
    "planner/api/serializers.py": {
        "The road is off by miles": (
            "POLYLINE_TOLERANCE = 0.05",
            "POLYLINE_TOLERANCE = 5",
        ),
        "Listed stops are estimated, and the other way round": (
            "return not stop.pump.listed",
            "return stop.pump.listed",
        ),
        "The second choice has a price in whole dollars": (
            'price = Rounded(3, source="pump.price", allow_null=True, default=None)',
            'price = Rounded(0, source="pump.price", allow_null=True, default=None)',
        ),
        "The links in an answer lead to another plan": (
            "urlencode(trip.request.as_query())",
            'urlencode({"start": trip.request.start, "finish": trip.request.finish})',
        ),
    },
    "planner/web/views.py": {
        "Google Maps starts in Antarctica": (
            'f"origin={trip.start.lat:.5f},{trip.start.lng:.5f}"',
            'f"origin={trip.start.lng:.5f},{trip.start.lat:.5f}"',
        ),
        "Google Maps gets more stops than it takes": (
            "'|'.join(points[:9])",
            "'|'.join(points)",
        ),
        "Every option leads to the same plan": (
            'query if option.recommended else query | {"stops": option.stops}',
            "query",
        ),
        "An option that costs more says that it saves": (
            '"costs_more": round(option.cost - trip.fuel.cost, 2)',
            '"costs_more": round(trip.fuel.cost - option.cost, 2)',
        ),
        "One more stop means two more stops": (
            '== len(trip.fuel.stops) + 1 and o["saves"] > 0',
            '== len(trip.fuel.stops) + 2 and o["saves"] > 0',
        ),
        "The bars are as long as each other": (
            "round(100 * trip.fuel.cost / trip.fuel.careless.cost, 1)",
            "100",
        ),
        "The page offers the trip that is already on it": (
            "        if ends != without\n",
            "",
        ),
        "The CDN doesn't keep the page": (
            '        response = render(request, "planner/trip.html", context)\n'
            '        response["Cache-Control"] = settings.CDN_CACHE\n',
            '        response = render(request, "planner/trip.html", context)\n',
        ),
        "The truck comes to a stop with a full tank": (
            '"before": round(stop.tank_before, 2)',
            '"before": round(stop.tank_after, 2)',
        ),
        "The stops are off the street map": (
            '"at": [stop.pump.station.lng, stop.pump.station.lat]',
            '"at": [stop.pump.station.lat, stop.pump.station.lng]',
        ),
        "The page jumps when the picture comes in": (
            '"image_height": picture_height(trip)',
            '"image_height": picture_height(trip) + 52',
        ),
    },
    "planner/web/profile.py": {
        "The signs hang upside down": (
            "round(float(np.interp(stop.pump.mile, miles, heights)), 2)",
            "round(100 - float(np.interp(stop.pump.mile, miles, heights)), 2)",
        ),
        "The dots are upside down": (
            'f"M{across(p.mile)} {100 - up(p.price):.1f}h0"',
            'f"M{across(p.mile)} {up(p.price):.1f}h0"',
        ),
        "Every road runs west": (
            "west = trip.finish.lng < trip.start.lng",
            "west = True",
        ),
        "The road runs over the stations": (
            "known) ** 2).min(axis=1)",
            "known) ** 2).max(axis=1)",
        ),
        "The road never touches the lowest price": (
            "return ((dips[:, None] + crest * apart).min(axis=0) - crest * apart).max(axis=1)",
            "return dips - 0.05",
        ),
        "The road goes up before the first price": (
            "miles = np.clip(miles, at[0], at[-1])",
            "miles = miles + 0.0",
        ),
        "The price lines are 10 cents off": (
            '"dollars": price,',
            '"dollars": price + 0.1,',
        ),
        "There is only one price line, so nobody can read the scale": (
            "if len(lines := _lines(low, top, step)) > 1)",
            "if len(lines := _lines(low, top, step)) > 0)",
        ),
        "A road without a single price has a price line": (
            "if not (trip.fuel.pumps or trip.fuel.stops):",
            "if False:",
        ),
        "The page opens on the start and not on the dip": (
            '"dip": round(float(np.interp(dip_mile, miles, heights)) / 100, 3)',
            '"dip": round(float(heights[0]) / 100, 3)',
        ),
        "It hides the holes in the price list": (
            "if end - start > EMPTY]",
            "if end - start > 100 * EMPTY]",
        ),
        "The paint comes off when the tank fills up": (
            "round(PAINT * (1 - fuel *",
            "round(PAINT * (0 + fuel *",
        ),
        "A dear stop has its sign in the dip": (
            '"over": round(max(min(up(stop.pump.price), 90) - ground, 0), 2)',
            '"over": 0',
        ),
        "The truck floats": (
            "truck = _parked(across(dip_mile), shape)",
            "truck = _parked(across(dip_mile), heights)",
        ),
    },
    "planner/web/headline.py": {
        "The dip is the first stop": (
            "key=lambda stop: (not stop.pump.listed, stop.pump.price)",
            "key=lambda stop: stop.number",
        ),
        "It names the state on a trip inside one": (
            "LONG_TRIP = 3",
            "LONG_TRIP = 1",
        ),
        "It names a small town on a trip across the country": (
            "LONG_TRIP = 3",
            "LONG_TRIP = 30",
        ),
        "It blames the visitor when a server is down": (
            "if problem.status >= 500:",
            "if False:",
        ),
    },
    "planner/web/atlas.py": {
        "The drawn map is upside down": (
            "float(100 * (y - self.top) / self.height)",
            "float(100 - 100 * (y - self.top) / self.height)",
        ),
        "Start and finish are swapped on the drawn map": (
            "(trip.start, line[0], line[-1]),",
            "(trip.finish, line[0], line[-1]),",
        ),
        "A short road is drawn so close that it could be anywhere": (
            "TEXAS = (1500, 1100)",
            "TEXAS = (100, 100)",
        ),
        "The street map opens on half the country": (
            "corners = _corners(_around(*ends))",
            "corners = _corners(frame)",
        ),
        "A stop sits on top of the start": (
            "x, y = step / np.hypot(*step) if",
            "x, y = -step / np.hypot(*step) if",
        ),
    },
    "planner/web/picture.py": {
        "The second column of the picture starts below the first": (
            '"y": TABLE + ROW * (i % in_a_column)',
            '"y": TABLE + ROW * i',
        ),
        "The picture cuts names off early": (
            "letters=90 if columns == 1 else 36",
            "letters=12",
        ),
        "A long name runs into the total": (
            "min(32, 1240 // len(title))",
            "32",
        ),
    },
    "planner/web/story.py": {
        "A link on my road leads nowhere on the page": (
            '"#road"',
            '"#chart"',
        ),
        "A link on my road leads to a file that isn't there": (
            'CODE + "planner/trip.py"',
            'CODE + "planner/journey.py"',
        ),
        "The dip on my road comes at the wrong place": (
            "DIP_AFTER, DIP_UP, DIP_WIDE = 5, 31, 0.75",
            "DIP_AFTER, DIP_UP, DIP_WIDE = 4, 31, 0.75",
        ),
    },
    "planner/web/raw_rows.py": {
        "A wrong count on the page": (
            "1,661 stations were found this way",
            "1,616 stations were found this way",
        ),
        "A row that is on another line of the price list": (
            "Row(7578,",
            "Row(7587,",
        ),
        "A wrong average on the page": (
            '"$3.659. ',
            '"$3.695. ',
        ),
    },
    "planner/templates/planner/trip.html": {
        "An estimate looks like a real total": (
            "{% if trip.fuel.estimated_cost %}<small>about</small> {% endif %}",
            "",
        ),
        "The headline counts one stop too few": (
            "in {{ trip.fuel.stops|length }} stop",
            "in {{ trip.fuel.stops|length|add:-1 }} stop",
        ),
    },
    "planner/templates/planner/stops.html": {
        "It arrives with what it started with": (
            "{{ trip.fuel.arrives_with|gallons }}",
            "{{ trip.request.start_gallons|gallons }}",
        ),
        "A station that isn't listed has an exact price": (
            "{% else %}about ${{ stop.pump.price|floatformat:2 }}{% endif %}</b>",
            "{% else %}{{ stop.pump.price|pump_price }}{% endif %}</b>",
        ),
        "It tells everyone not to miss a stop that can be missed": (
            "{% elif stop.pump.listed %}<p",
            "{% endif %}{% if stop.pump.listed %}<p",
        ),
    },
    "planner/templates/planner/worth.html": {
        "An option that saves money has a plus in front": (
            "−${{ option.saves",
            "+${{ option.saves",
        ),
        "The dearer bar has the cheaper total": (
            "${{ trip.fuel.careless.cost|floatformat:2|intcomma }}</dd>",
            "${{ trip.fuel.cost|floatformat:2|intcomma }}</dd>",
        ),
    },
    "config/middleware.py": {
        "Other sites can't call the API": (
            '    "Access-Control-Allow-Origin": "*",\n',
            "",
        ),
    },
    "config/settings.py": {
        "The truck does 5 miles to the gallon": (
            "MILES_PER_GALLON = 10",
            "MILES_PER_GALLON = 5",
        ),
        "The tank is good for 400 miles": (
            "TANK_MILES = 500",
            "TANK_MILES = 400",
        ),
        "A stop has to save $5": (
            "STOP_COST = 10.0",
            "STOP_COST = 5.0",
        ),
        "The page can load anything from anywhere": (
            '"default-src": [CSP.SELF]',
            '"default-src": ["*"]',
        ),
        "One visitor can ask for 100 trips a second": (
            '"trips": "60/min"',
            '"trips": "6000/min"',
        ),
    },
}
