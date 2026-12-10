import numpy as np
import pytest

from planner.geo.geometry import cumulative_miles
from planner.optimizer import NoFeasiblePlan
from planner.services.errors import InvalidParameter
from planner.services.routing import Route
from planner.services.trip import plan_trip
from tests.helpers import make_index

# Synthetic straight route along lat 35 from lon -100 to -80 (~1,130 mi), whatever the inputs.
LINE = np.column_stack([np.full(400, 35.0), np.linspace(-100, -80, 400)])
LINE_MILES = float(cumulative_miles(LINE)[-1])


def _patch_route(monkeypatch, cached: bool):
    calls = []

    def fake_get_route(start, end):
        calls.append((start, end))
        return Route(latlon=LINE, distance_miles=LINE_MILES, duration_s=60_000, provider="osrm"), cached

    monkeypatch.setattr("planner.services.trip.get_route", fake_get_route)
    return calls


@pytest.fixture
def fake_route(monkeypatch):
    return _patch_route(monkeypatch, cached=False)


@pytest.fixture
def fake_route_cached(monkeypatch):
    return _patch_route(monkeypatch, cached=True)


@pytest.fixture
def fake_index(monkeypatch):
    # a station roughly every 150 miles, alternating prices
    lons = np.linspace(-99.5, -80.5, 8)
    idx = make_index(*[(35.0, float(lon), 3.0 + (i % 2)) for i, lon in enumerate(lons)])
    monkeypatch.setattr("planner.services.trip.get_station_index", lambda: idx)
    return idx


def test_plan_trip_city_inputs_one_api_call(fake_route, fake_index, place_lookup_fixture):
    res = plan_trip("Big Cabin, OK", "Tomah, WI")
    assert res.external_api_calls == 1 and not res.route_cached
    assert len(res.plan.stops) >= 2
    assert res.corridor_station_count == 8
    assert set(res.timings_ms) == {"geocode", "route", "corridor", "optimize", "total"}
    assert res.start_fuel_pct == 100


def test_cached_route_reports_zero_calls(fake_route_cached, fake_index, place_lookup_fixture):
    res = plan_trip("Big Cabin, OK", "Tomah, WI")
    assert res.external_api_calls == 0 and res.route_cached


def test_same_start_and_finish(fake_route, fake_index, place_lookup_fixture):
    res = plan_trip("Big Cabin, OK", "Big Cabin, OK")
    assert res.plan.stops == [] and res.plan.total_cost == 0 and res.external_api_calls == 0
    assert fake_route == []  # routing skipped


def test_lower_start_fuel_buys_more(fake_route, fake_index, place_lookup_fixture):
    full = plan_trip("Big Cabin, OK", "Tomah, WI")
    low = plan_trip("Big Cabin, OK", "Tomah, WI", start_fuel_pct=40)
    assert low.plan.total_gallons_purchased == pytest.approx(full.plan.total_gallons_purchased + 30)


@pytest.mark.parametrize("pct", [0, -5, 101])
def test_bad_start_fuel_rejected(pct):
    with pytest.raises(InvalidParameter):
        plan_trip("Big Cabin, OK", "Tomah, WI", start_fuel_pct=pct)


def test_infeasible_propagates(fake_route, monkeypatch, place_lookup_fixture):
    monkeypatch.setattr("planner.services.trip.get_station_index", lambda: make_index())
    with pytest.raises(NoFeasiblePlan):
        plan_trip("Big Cabin, OK", "Tomah, WI")


def test_mileage_is_scaled_to_provider_road_distance(monkeypatch, fake_index, place_lookup_fixture):
    road_miles = LINE_MILES * 1.1  # roads are longer than the polyline's straight segments

    def fake_get_route(start, end):
        return Route(latlon=LINE, distance_miles=road_miles, duration_s=1, provider="osrm"), False

    monkeypatch.setattr("planner.services.trip.get_route", fake_get_route)
    res = plan_trip("Big Cabin, OK", "Tomah, WI")
    assert res.plan.total_gallons_used == pytest.approx(road_miles / 10)
    assert res.plan.total_gallons_purchased == pytest.approx((road_miles - 500) / 10)


def test_stop_penalty_defaults_from_settings_and_is_passed(
    monkeypatch, fake_route, fake_index, place_lookup_fixture
):
    seen = []
    import planner.services.trip as trip

    real = trip.plan_fuel_stops

    def spy(*args, **kwargs):
        seen.append(kwargs["stop_penalty_usd"])
        return real(*args, **kwargs)

    monkeypatch.setattr(trip, "plan_fuel_stops", spy)
    default = plan_trip("Big Cabin, OK", "Tomah, WI")
    plan_trip("Big Cabin, OK", "Tomah, WI", stop_penalty_usd=0)
    assert seen == [5.0, 0.0] and default.stop_penalty_usd == 5.0


@pytest.mark.parametrize("penalty", [-1, 1001])
def test_bad_stop_penalty_rejected(penalty):
    with pytest.raises(InvalidParameter):
        plan_trip("Big Cabin, OK", "Tomah, WI", stop_penalty_usd=penalty)


def test_cached_geocode_is_not_counted_as_api_call(fake_route_cached, fake_index, monkeypatch):
    from planner.services.geocoding import Location

    locs = {
        "a": Location("A", 35.0, -100.0, "geocoder", from_cache=True),
        "b": Location("B", 35.0, -80.0, "geocoder", from_cache=False),
    }
    monkeypatch.setattr("planner.services.trip.resolve_location", lambda text: locs[text])
    assert plan_trip("a", "b").external_api_calls == 1
