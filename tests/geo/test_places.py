import pytest

from planner.geo.places import PlaceLookup


def test_lookup_hits_and_misses(fixtures_dir):
    pl = PlaceLookup.from_csv(fixtures_dir / "places_small.csv")
    lat, lon = pl.lookup("Big Cabin", "OK")
    assert lat == pytest.approx(36.54, abs=0.05) and lon == pytest.approx(-95.22, abs=0.05)
    assert pl.lookup("Big Cabin", "TX") is None  # state matters
    assert pl.lookup("Nowhere", "OK") is None
    assert pl.lookup("big cabin", "ok") is not None  # case-insensitive


def test_lookup_normalizes_query(fixtures_dir):
    pl = PlaceLookup.from_csv(fixtures_dir / "places_small.csv")
    assert pl.lookup("  Gila  Bend ", "az") is not None


def test_lookup_ignores_internal_spaces_as_fallback(fixtures_dir):
    pl = PlaceLookup.from_csv(fixtures_dir / "places_small.csv")
    assert pl.lookup("Mc Calla", "AL") is not None
    assert pl.lookup("La Salle", "IL") is not None
