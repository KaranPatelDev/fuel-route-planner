"""Cheapest fuel-stop plan along a fixed route ("gas station problem", greedy).

From each stop the vehicle looks at every station it could reach on a full tank:

* if one of them is cheaper than here, buy only enough fuel to reach the first such station;
* otherwise this is the cheapest fuel in range, so fill up and move to the cheapest station
  in range (or buy just enough to finish if the destination is in range).

With linear prices this greedy choice is optimal; ``tests/test_optimizer.py`` cross-checks it
against an exhaustive DP. All distances are in miles; fuel is tracked as miles of range.
"""

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass

from .stations_index import RouteStation

_EPS = 1e-9


@dataclass(frozen=True)
class FuelStop:
    station: RouteStation
    gallons: float
    cost: float
    fuel_on_arrival_gallons: float


@dataclass(frozen=True)
class FuelPlan:
    stops: list[FuelStop]
    total_gallons_purchased: float
    total_cost: float
    total_gallons_used: float


class NoFeasiblePlan(Exception):
    def __init__(self, gap_start_mile: float, gap_end_mile: float):
        self.gap_start_mile = gap_start_mile
        self.gap_end_mile = gap_end_mile
        super().__init__(
            f"No reachable fuel station between mile {gap_start_mile:.0f} and mile {gap_end_mile:.0f}"
        )


def plan_fuel_stops(
    stations: Sequence[RouteStation],
    total_miles: float,
    *,
    max_range_miles: float,
    mpg: float,
    start_fuel_miles: float,
) -> FuelPlan:
    route_stations = sorted((s for s in stations if 0 <= s.mile < total_miles), key=lambda s: s.mile)
    miles = [s.mile for s in route_stations]

    stops: list[FuelStop] = []
    pos_mile, pos_price, pos_index = 0.0, math.inf, -1  # origin: nothing to buy here
    fuel = min(start_fuel_miles, max_range_miles)

    def buy(amount_miles: float) -> None:
        nonlocal fuel
        if amount_miles > _EPS:
            gallons = amount_miles / mpg
            stops.append(
                FuelStop(
                    station=route_stations[pos_index],
                    gallons=gallons,
                    cost=gallons * pos_price,
                    fuel_on_arrival_gallons=fuel / mpg,
                )
            )
            fuel += amount_miles

    while True:
        reach = fuel if pos_index < 0 else max_range_miles
        lo = pos_index + 1
        hi = bisect.bisect_right(miles, min(pos_mile + reach, total_miles) + _EPS, lo=lo)
        ahead = range(lo, hi)
        cheaper = next((i for i in ahead if route_stations[i].price < pos_price), None)

        if cheaper is None and total_miles - pos_mile <= reach + _EPS:
            buy(max(0.0, (total_miles - pos_mile) - fuel))
            break
        if cheaper is not None:
            target = cheaper
            buy(max(0.0, (miles[target] - pos_mile) - fuel))
        elif ahead:
            target = min(ahead, key=lambda i: (route_stations[i].price, miles[i]))
            buy(max_range_miles - fuel)
        else:
            gap_end = miles[lo] if lo < len(miles) else total_miles
            raise NoFeasiblePlan(pos_mile, gap_end)

        fuel -= miles[target] - pos_mile
        pos_mile, pos_price, pos_index = miles[target], route_stations[target].price, target

    purchased = sum(s.gallons for s in stops)
    return FuelPlan(
        stops=stops,
        total_gallons_purchased=purchased,
        total_cost=sum(s.cost for s in stops),
        total_gallons_used=total_miles / mpg,
    )
