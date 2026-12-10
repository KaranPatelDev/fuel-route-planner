import numpy as np
import pytest

from planner.optimizer import FuelPlan, FuelStop
from planner.services.geocoding import Location
from planner.services.routing import Route
from planner.services.trip import TripResult
from tests.helpers import st


def make_trip_result(n_points: int = 50, stop_name: str = "PILOT #1") -> TripResult:
    latlon = np.column_stack([np.linspace(41.88, 32.78, n_points), np.linspace(-87.63, -96.80, n_points)])
    s1 = st(120.0, 3.10)
    s1 = type(s1)(
        **{**{f: getattr(s1, f) for f in s1.__slots__}, "name": stop_name, "lat": 40.0, "lon": -89.0}
    )
    s2 = st(560.0, 2.95)
    stops = [
        FuelStop(station=s1, gallons=40.0, cost=124.0, fuel_on_arrival_gallons=10.0),
        FuelStop(station=s2, gallons=20.0, cost=59.0, fuel_on_arrival_gallons=5.0),
    ]
    return TripResult(
        start=Location("Chicago, IL", 41.88, -87.63, "places"),
        finish=Location("Dallas, TX", 32.78, -96.80, "places"),
        route=Route(latlon=latlon, distance_miles=961.5, duration_s=50_000, provider="osrm"),
        plan=FuelPlan(stops=stops, total_gallons_purchased=60.0, total_cost=183.0, total_gallons_used=96.15),
        start_fuel_pct=100,
        stop_penalty_usd=5.0,
        corridor_station_count=42,
        external_api_calls=1,
        route_cached=False,
        timings_ms={"geocode": 0.1, "route": 900.0, "corridor": 20.0, "optimize": 1.0, "total": 921.1},
    )


@pytest.fixture
def fake_trip_result(monkeypatch):
    result = make_trip_result()
    monkeypatch.setattr("planner.api.views.plan_trip", lambda *a, **k: result)
    return result


@pytest.fixture
def trip_result_5000_points():
    return make_trip_result(n_points=5000)
