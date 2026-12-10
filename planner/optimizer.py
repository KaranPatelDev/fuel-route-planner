"""Cheapest fuel-stop plan along a fixed route.

Objective: minimize ``fuel cost + stop_penalty_usd × number_of_stops``. With a zero penalty
this is the classic "gas station problem" (pure cheapest fuel); a small penalty models the
driver's time and stops the plan from pulling over for one gallon to save a few cents.

Key property (Khuller, Malekian & Mestre, "To fill or not to fill", 2007): some optimal plan
buys, at every stop, either **a full tank** or **just enough fuel to reach the next stop**.
So the fuel level on arrival at a stop is one of only a few values:

* ``0``                    - the previous stop bought just enough to get here;
* ``R - d(i, j)``          - the previous stop ``i`` filled the tank;
* ``start_fuel - mile_j``  - no stop yet, still on the starting fuel.

That gives a dynamic program over stations in mile order with O(stations in range) states per
station; the "just enough" transitions use a prefix minimum over arrival levels, so a
cross-country route (~250 stations) plans in tens of milliseconds.
``tests/test_optimizer.py`` cross-checks the result against an exhaustive brute force.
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


@dataclass
class _State:
    fuel: float  # miles of range on arrival
    cost: float  # objective so far (fuel cost + penalties)
    prev: tuple[int, int] | None  # (station index, state index) of the previous stop
    bought_prev: float  # miles of fuel bought at the previous stop


def plan_fuel_stops(
    stations: Sequence[RouteStation],
    total_miles: float,
    *,
    max_range_miles: float,
    mpg: float,
    start_fuel_miles: float,
    stop_penalty_usd: float = 0.0,
) -> FuelPlan:
    cap = max_range_miles
    start = min(start_fuel_miles, cap)
    used = total_miles / mpg
    if total_miles <= start + _EPS:
        return FuelPlan(stops=[], total_gallons_purchased=0.0, total_cost=0.0, total_gallons_used=used)

    route = sorted((s for s in stations if 0 <= s.mile < total_miles), key=lambda s: s.mile)
    _check_reachable(route, total_miles, start, cap)

    miles = [s.mile for s in route]
    per_mile = [s.price / mpg for s in route]  # dollars per mile of range
    states: list[list[_State]] = [[] for _ in route]
    arrive_empty: list[_State | None] = [None] * len(route)

    for j, mile in enumerate(miles):  # still on the starting fuel
        if mile > start + _EPS:
            break
        states[j].append(_State(start - mile, 0.0, None, 0.0))

    best_final: tuple[float, int, int, float] | None = None  # (objective, station, state, bought)

    for i, mile_i in enumerate(miles):
        if arrive_empty[i] is not None:
            states[i].append(arrive_empty[i])
        here = states[i]
        if not here:
            continue
        price = per_mile[i]

        # Finish: buy just enough to reach the destination.
        to_end = total_miles - mile_i
        if to_end <= cap + _EPS:
            for k, s in enumerate(here):
                buy = max(0.0, to_end - s.fuel)
                total = s.cost + buy * price + (stop_penalty_usd if buy > _EPS else 0.0)
                if best_final is None or total < best_final[0] - _EPS:
                    best_final = (total, i, k, buy)

        hi = bisect.bisect_right(miles, mile_i + cap + _EPS, lo=i + 1)
        if hi == i + 1:
            continue

        # Fill up here, then drive to any station in range.
        fill_k, fill_cost = min(
            ((k, s.cost + (cap - s.fuel) * price) for k, s in enumerate(here) if cap - s.fuel > _EPS),
            key=lambda kc: kc[1],
            default=(None, math.inf),
        )
        # Just enough to reach station j: min over arrival levels below d of (cost - fuel*price).
        order = sorted(range(len(here)), key=lambda k: here[k].fuel)
        levels = [here[k].fuel for k in order]
        prefix: list[tuple[float, int]] = []
        for k in order:
            val = here[k].cost - here[k].fuel * price
            prefix.append((val, k) if not prefix or val < prefix[-1][0] else prefix[-1])

        for j in range(i + 1, hi):
            d = miles[j] - mile_i
            if fill_k is not None:
                states[j].append(
                    _State(cap - d, fill_cost + stop_penalty_usd, (i, fill_k), cap - here[fill_k].fuel)
                )
            n_below = bisect.bisect_left(levels, d - _EPS)
            if n_below:
                val, k = prefix[n_below - 1]
                total = val + d * price + stop_penalty_usd
                current = arrive_empty[j]
                if current is None or total < current.cost - _EPS:
                    arrive_empty[j] = _State(0.0, total, (i, k), d - here[k].fuel)

    if best_final is None:  # unreachable after _check_reachable, kept as a guard
        raise NoFeasiblePlan(0.0, total_miles)

    # Walk back from the destination to list the purchases.
    stops: list[FuelStop] = []
    _, i, k, bought = best_final
    while True:
        s = states[i][k]
        if bought > _EPS:
            gallons = bought / mpg
            stops.append(FuelStop(route[i], gallons, gallons * route[i].price, s.fuel / mpg))
        if s.prev is None:
            break
        bought = s.bought_prev
        i, k = s.prev
    stops.reverse()

    return FuelPlan(
        stops=stops,
        total_gallons_purchased=sum(s.gallons for s in stops),
        total_cost=sum(s.cost for s in stops),
        total_gallons_used=used,
    )


def _check_reachable(route: Sequence[RouteStation], total_miles: float, start: float, cap: float) -> None:
    """Raise NoFeasiblePlan at the first stretch the vehicle cannot cover."""
    position, reach = 0.0, start
    for s in route:
        if s.mile - position > reach + _EPS:
            raise NoFeasiblePlan(position, s.mile)
        position, reach = s.mile, cap
    if total_miles - position > reach + _EPS:
        raise NoFeasiblePlan(position, total_miles)
