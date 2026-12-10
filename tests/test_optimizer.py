import random

import pytest

from planner.optimizer import NoFeasiblePlan, plan_fuel_stops
from tests.helpers import st

K = dict(max_range_miles=500, mpg=10)


def test_no_stops_when_within_range():
    plan = plan_fuel_stops([st(100, 3.0)], 300, start_fuel_miles=500, **K)
    assert plan.stops == [] and plan.total_cost == 0
    assert plan.total_gallons_used == pytest.approx(30)


def test_buys_only_enough_to_reach_cheaper_station():
    plan = plan_fuel_stops([st(100, 4.0), st(300, 3.0)], 700, start_fuel_miles=150, **K)
    assert [(s.station.mile, round(s.gallons, 2)) for s in plan.stops] == [(100, 15.0), (300, 40.0)]
    assert plan.total_cost == pytest.approx(15 * 4.0 + 40 * 3.0)  # 180.0


def test_fills_up_when_current_is_cheapest_in_range():
    plan = plan_fuel_stops([st(100, 3.0), st(550, 4.0)], 1000, start_fuel_miles=100, **K)
    assert [round(s.gallons, 2) for s in plan.stops] == [50.0, 40.0]
    assert plan.total_cost == pytest.approx(50 * 3.0 + 40 * 4.0)  # 310.0


def test_when_filling_moves_to_cheapest_reachable_not_nearest():
    plan = plan_fuel_stops([st(0.5, 3.0), st(200, 4.0), st(400, 3.5)], 900, start_fuel_miles=10, **K)
    assert [s.station.mile for s in plan.stops] == [0.5, 400]


def test_stations_past_destination_are_ignored():
    plan = plan_fuel_stops([st(100, 5.0), st(650, 1.0)], 600, start_fuel_miles=150, **K)
    assert [s.station.mile for s in plan.stops] == [100]
    assert plan.stops[0].gallons == pytest.approx(45.0)


def test_raises_when_gap_exceeds_range():
    with pytest.raises(NoFeasiblePlan) as e:
        plan_fuel_stops([st(100, 3.0), st(700, 3.0)], 900, start_fuel_miles=500, **K)
    assert (e.value.gap_start_mile, e.value.gap_end_mile) == (100, 700)


def test_raises_when_first_station_unreachable():
    with pytest.raises(NoFeasiblePlan) as e:
        plan_fuel_stops([st(80, 3.0)], 600, start_fuel_miles=50, **K)
    assert (e.value.gap_start_mile, e.value.gap_end_mile) == (0, 80)


def test_raises_when_no_stations_and_destination_out_of_range():
    with pytest.raises(NoFeasiblePlan) as e:
        plan_fuel_stops([], 900, start_fuel_miles=500, **K)
    assert (e.value.gap_start_mile, e.value.gap_end_mile) == (0, 900)


def test_never_exceeds_tank_and_never_runs_dry():
    rng = random.Random(7)
    stations = sorted(
        (st(rng.uniform(0, 2800), rng.uniform(2.7, 6.4)) for _ in range(400)), key=lambda s: s.mile
    )
    plan = plan_fuel_stops(stations, 2800, start_fuel_miles=500, **K)
    for s in plan.stops:
        assert s.fuel_on_arrival_gallons >= -1e-6
        assert s.fuel_on_arrival_gallons + s.gallons <= 50 + 1e-6
    assert plan.total_gallons_purchased == pytest.approx((2800 - 500) / 10, abs=1e-6)


def test_greedy_matches_brute_force_on_small_cases():
    """Cross-check against an exhaustive DP over integer-mile fuel levels."""
    rng = random.Random(3)
    feasible = 0
    for _ in range(150):
        total = rng.randint(60, 140) * 10
        stations = sorted(
            (
                st(rng.randint(1, total // 10 - 1) * 10, round(rng.uniform(3, 5), 2))
                for _ in range(rng.randint(8, 20))
            ),
            key=lambda s: s.mile,
        )
        try:
            plan = plan_fuel_stops(stations, total, start_fuel_miles=200, max_range_miles=300, mpg=10)
        except NoFeasiblePlan:
            assert _brute_force(stations, total, 200, 300) is None
            continue
        assert plan.total_cost == pytest.approx(_brute_force(stations, total, 200, 300), abs=1e-6)
        feasible += 1
    assert feasible >= 50  # the check must exercise real plans, not just infeasible inputs


def _brute_force(stations, total, start, cap, penalty=0.0):
    """Min (cost + penalty per purchase) DP over 10-mile fuel steps (inputs are multiples of 10)."""
    inf = float("inf")
    points = [(0, None)] + [(int(s.mile), s.price) for s in stations] + [(total, None)]
    best = {start: 0.0}  # fuel level at current point -> min cost
    for (pos, price), (nxt, _) in zip(points, points[1:], strict=False):
        if price is not None:  # may buy any amount here
            expanded = {}
            for fuel, cost in best.items():
                for extra in range(0, cap - fuel + 1, 10):
                    c = cost + extra / 10 * price + (penalty if extra else 0)
                    if c < expanded.get(fuel + extra, inf):
                        expanded[fuel + extra] = c
            best = expanded
        d = nxt - pos
        best = {f - d: c for f, c in best.items() if f >= d}
        if not best:
            return None
    return min(best.values())


def test_stop_penalty_trades_cents_for_fewer_stops():
    stations = [st(300, 3.00), st(310, 2.99)]
    cheap = plan_fuel_stops(stations, 800, start_fuel_miles=300, **K)
    assert [s.station.mile for s in cheap.stops] == [300, 310]
    assert cheap.total_cost == pytest.approx(1 * 3.00 + 49 * 2.99)
    fewer = plan_fuel_stops(stations, 800, start_fuel_miles=300, stop_penalty_usd=5, **K)
    assert [s.station.mile for s in fewer.stops] == [300]
    assert fewer.total_cost == pytest.approx(50 * 3.00)


def test_penalized_plan_matches_brute_force():
    rng = random.Random(11)
    feasible = 0
    for _ in range(150):
        total = rng.randint(60, 140) * 10
        stations = sorted(
            (
                st(rng.randint(1, total // 10 - 1) * 10, round(rng.uniform(3, 5), 2))
                for _ in range(rng.randint(8, 20))
            ),
            key=lambda s: s.mile,
        )
        try:
            plan = plan_fuel_stops(
                stations, total, start_fuel_miles=200, max_range_miles=300, mpg=10, stop_penalty_usd=4.0
            )
        except NoFeasiblePlan:
            continue
        objective = plan.total_cost + 4.0 * len(plan.stops)
        assert objective == pytest.approx(_brute_force(stations, total, 200, 300, penalty=4.0), abs=1e-6)
        feasible += 1
    assert feasible >= 50
