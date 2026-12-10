import numpy as np
import pytest

from planner.geo.geometry import (
    cumulative_miles,
    densify,
    haversine_miles,
    miles_to_chord,
    to_unit_xyz,
)


def test_haversine_nyc_la():
    assert haversine_miles(40.7128, -74.0060, 34.0522, -118.2437) == pytest.approx(2445, abs=5)


def test_haversine_vectorized():
    d = haversine_miles(np.array([35.0, 35.0]), np.array([-100.0, -100.0]), 35.0, np.array([-100.0, -99.0]))
    assert d.shape == (2,) and d[0] == 0 and d[1] == pytest.approx(56.6, abs=0.5)


def test_cumulative_is_monotonic_and_sums():
    pts = np.array([[35.0, -100.0], [35.0, -99.0], [35.0, -98.0]])
    cum = cumulative_miles(pts)
    assert cum[0] == 0 and np.all(np.diff(cum) > 0)
    assert cum[-1] == pytest.approx(2 * haversine_miles(35, -100, 35, -99), rel=1e-9)


def test_densify_caps_spacing():
    pts = np.array([[35.0, -100.0], [35.0, -90.0]])
    d_pts, d_cum = densify(pts, cumulative_miles(pts), step_miles=0.5)
    assert np.max(np.diff(d_cum)) <= 0.5 + 1e-9
    assert d_cum[-1] == pytest.approx(cumulative_miles(pts)[-1])
    assert d_pts[0].tolist() == [35.0, -100.0] and d_pts[-1].tolist() == [35.0, -90.0]


def test_chord_matches_xyz_distance():
    a = to_unit_xyz(np.array(35.0), np.array(-100.0))
    b = to_unit_xyz(np.array(35.0), np.array(-99.0))
    assert np.linalg.norm(a - b) == pytest.approx(
        miles_to_chord(haversine_miles(35, -100, 35, -99)), rel=1e-6
    )
