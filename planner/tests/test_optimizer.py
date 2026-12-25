import random
from functools import cache
from unittest import TestCase

from planner.optimizer import cheapest_plan


def solve(miles, costs, trip, tank=500, start=50, finish=50, stop_cost=0.0, left=0, buy=1):
    stop_costs = [stop_cost] * len(miles)
    return cheapest_plan(miles, costs, trip, tank, start, finish, stop_costs, left, buy)


def price_of(plan, costs, stop_cost=0.0):
    return sum(costs[i] * bought + stop_cost for i, bought in plan)


def try_everything(miles, costs, trip, tank, start, finish, stop_cost, left_to_stop, least_to_buy):
    """The slow, obviously right answer: try every purchase at every station."""

    @cache
    def cost_from(i, fuel):
        ahead = (miles[i + 1] if i + 1 < len(miles) else trip) - (miles[i] if i >= 0 else 0)
        options = []
        may_buy = range(least_to_buy, tank - fuel + 1) if i >= 0 and fuel >= left_to_stop else []
        for bought in [0, *may_buy]:
            left = fuel + bought - ahead
            if left < 0:
                continue
            paid = costs[i] * bought + stop_cost if bought else 0
            if i + 1 < len(miles):
                options.append(paid + cost_from(i + 1, left))
            elif left >= finish:
                options.append(paid)
        return min(options, default=float("inf"))

    return cost_from(-1, start)


class CheapestPlanTests(TestCase):
    def test_matches_trying_every_plan(self):
        rng = random.Random(2026)
        solved = impossible = 0
        for _ in range(600):
            tank, trip = rng.randint(6, 14), rng.randint(5, 40)
            miles = sorted(rng.randint(0, trip) for _ in range(rng.randint(1, 6)))
            costs = [rng.randint(20, 40) / 100 for _ in miles]
            start, finish = rng.randint(0, tank), rng.randint(0, tank)
            stop_cost = rng.choice([0, 0.05, 0.5])
            rules = tank, start, finish, stop_cost, rng.randint(0, 2), rng.randint(1, 3)

            best = try_everything(tuple(miles), tuple(costs), trip, *rules)
            plan = solve(miles, costs, trip, *rules)
            if plan is None:
                self.assertEqual(best, float("inf"))
                impossible += 1
            else:
                self.assertAlmostEqual(price_of(plan, costs, stop_cost), best, places=9)
                solved += 1
        self.assertGreater(solved, 100)
        self.assertGreater(impossible, 50)

    def test_buys_just_enough_to_reach_a_cheaper_station(self):
        # $0.40 a mile at mile 40, $0.30 at mile 240. Buy 190 miles, not a full tank.
        plan = solve([40, 240], [0.40, 0.30], trip=500)
        self.assertEqual(plan, [(0, 190), (1, 310)])

    def test_fills_up_before_the_price_goes_up(self):
        plan = solve([0, 300], [0.30, 0.40], trip=700, start=0, finish=0)
        self.assertEqual(plan, [(0, 500), (1, 200)])

    def test_never_runs_dry_or_overfills(self):
        rng = random.Random(7)
        miles = sorted(rng.sample(range(2800), 300))
        costs = [rng.uniform(0.27, 0.42) for _ in miles]
        fuel, here = 50, 0
        for index, bought in solve(miles, costs, trip=2800):
            fuel -= miles[index] - here
            here = miles[index]
            self.assertGreaterEqual(fuel, 0)
            fuel += bought
            self.assertLessEqual(fuel, 500)
        self.assertEqual(fuel - (2800 - here), 50)

    def test_a_cost_per_stop_means_fewer_stops(self):
        miles, costs = list(range(0, 1000, 50)), [0.30 - i * 0.0001 for i in range(20)]
        many, few = (solve(miles, costs, 1000, stop_cost=c) for c in (0, 5))
        self.assertGreater(len(many), len(few))

    def test_a_gap_longer_than_the_tank_has_no_plan(self):
        self.assertIsNone(solve([10, 600], [0.3, 0.3], trip=700))
