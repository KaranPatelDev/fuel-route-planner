import pytest

from planner.geo.outline import point_in_us


@pytest.mark.parametrize(
    "name,lat,lon",
    [
        ("New York", 40.7128, -74.0060),
        ("central Nevada desert (US-50)", 39.5, -116.8),
        ("Detroit", 42.33, -83.05),
        ("San Diego", 32.72, -117.16),
        ("Key West", 24.555, -81.78),
    ],
)
def test_us_points_inside(name, lat, lon):
    assert point_in_us(lat, lon), name


@pytest.mark.parametrize(
    "name,lat,lon",
    [
        ("Toronto", 43.65, -79.38),
        ("Monterrey", 25.67, -100.31),
        ("Windsor ON", 42.30, -83.02),
        ("Tijuana", 32.51, -117.04),
        ("Vancouver", 49.28, -123.12),
        ("Atlantic", 35.0, -70.0),
    ],
)
def test_foreign_points_outside(name, lat, lon):
    assert not point_in_us(lat, lon), name
