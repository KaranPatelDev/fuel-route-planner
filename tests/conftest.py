from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture
def api_client():
    from rest_framework.test import APIClient

    return APIClient()


@pytest.fixture(autouse=True)
def _clear_cache():
    from django.core.cache import cache

    from planner.stations_index import reset_station_index

    cache.clear()
    reset_station_index()
    yield
    cache.clear()
    reset_station_index()


@pytest.fixture
def place_lookup(fixtures_dir):
    from planner.geo.places import PlaceLookup

    return PlaceLookup.from_csv(fixtures_dir / "places_small.csv")


@pytest.fixture
def place_lookup_fixture(monkeypatch, place_lookup):
    """Route all runtime City, ST lookups to the small fixture file."""
    monkeypatch.setattr("planner.services.geocoding.get_place_lookup", lambda: place_lookup)
    return place_lookup
