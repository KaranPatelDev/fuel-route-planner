import time

import numpy as np
import pytest

from planner.geo.geometry import cumulative_miles
from planner.optimizer import plan_fuel_stops
from planner.stations_index import StationIndex


@pytest.fixture(scope="module")
def synthetic_8k_index():
    rng = np.random.default_rng(42)
    lats = rng.uniform(25.0, 49.0, 8000)
    lons = rng.uniform(-124.0, -67.0, 8000)
    prices = rng.uniform(2.7, 6.4, 8000)
    return StationIndex(
        [
            dict(opis_id=i, name=f"S{i}", address="", city="", state="", retail_price=p, lat=la, lon=lo)
            for i, (la, lo, p) in enumerate(zip(lats, lons, prices, strict=True))
        ]
    )


@pytest.fixture(scope="module")
def synthetic_route():
    t = np.linspace(0, 1, 6000)
    lat = 40.71 + (34.05 - 40.71) * t + 0.5 * np.sin(t * 40)
    lon = -74.00 + (-118.24 + 74.00) * t
    return np.column_stack([lat, lon])


def test_engine_fast_on_cross_country_route(synthetic_8k_index, synthetic_route):
    t = time.perf_counter()
    cum = cumulative_miles(synthetic_route)
    stations = synthetic_8k_index.stations_along_route(synthetic_route, cum, 10)
    plan = plan_fuel_stops(
        stations, float(cum[-1]), max_range_miles=500, mpg=10, start_fuel_miles=500, stop_penalty_usd=5
    )
    elapsed = time.perf_counter() - t
    assert len(stations) > 50 and plan.stops
    assert elapsed < 0.3, f"corridor + optimizer took {elapsed * 1000:.0f} ms"


@pytest.mark.django_db
def test_load_stations_refreshes_in_memory_index(fixtures_dir, monkeypatch, place_lookup):
    from django.core.management import call_command

    from planner.stations_index import get_station_index

    monkeypatch.setattr("planner.management.commands.load_stations.get_place_lookup", lambda: place_lookup)
    assert len(get_station_index()) == 0
    call_command("load_stations", csv=str(fixtures_dir / "stations_small.csv"))
    assert len(get_station_index()) == 2
