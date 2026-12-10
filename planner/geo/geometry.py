"""Vectorized spherical geometry helpers. Coordinates are always (lat, lon) in degrees."""

import numpy as np

EARTH_RADIUS_MILES = 3958.8


def haversine_miles(lat1, lon1, lat2, lon2):
    """Great-circle distance in miles; accepts scalars or numpy arrays (broadcast)."""
    lat1, lon1, lat2, lon2 = (np.radians(np.asarray(v, dtype=float)) for v in (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    d = 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))
    return float(d) if np.ndim(d) == 0 else d


def cumulative_miles(latlon: np.ndarray) -> np.ndarray:
    """Distance from the first point to every point along a polyline of shape (N, 2)."""
    latlon = np.asarray(latlon, dtype=float)
    if len(latlon) < 2:
        return np.zeros(len(latlon))
    seg = haversine_miles(latlon[:-1, 0], latlon[:-1, 1], latlon[1:, 0], latlon[1:, 1])
    return np.concatenate(([0.0], np.cumsum(seg)))


def densify(latlon: np.ndarray, cum: np.ndarray, step_miles: float = 0.5) -> tuple[np.ndarray, np.ndarray]:
    """Linearly interpolate so consecutive points are at most ``step_miles`` apart."""
    latlon = np.asarray(latlon, dtype=float)
    if len(latlon) < 2 or cum[-1] == 0:
        return latlon, np.asarray(cum, dtype=float)
    seg = np.diff(cum)
    pieces = np.maximum(1, np.ceil(seg / step_miles).astype(int))
    if np.all(pieces == 1):
        return latlon, np.asarray(cum, dtype=float)
    seg_idx = np.repeat(np.arange(len(seg)), pieces)
    frac = _fractions(pieces)
    start, end = latlon[seg_idx], latlon[seg_idx + 1]
    pts = start + (end - start) * frac[:, None]
    new_cum = cum[seg_idx] + seg[seg_idx] * frac
    return np.vstack([pts, latlon[-1:]]), np.concatenate([new_cum, cum[-1:]])


def _fractions(pieces: np.ndarray) -> np.ndarray:
    """Vectorized ``concatenate([arange(n) / n for n in pieces])``."""
    offsets = np.repeat(np.cumsum(pieces) - pieces, pieces)
    return (np.arange(pieces.sum()) - offsets) / np.repeat(pieces, pieces)


def to_unit_xyz(lat, lon) -> np.ndarray:
    """Points on the unit sphere, shape (..., 3); Euclidean distance there is the chord."""
    lat_r, lon_r = np.radians(lat), np.radians(lon)
    cos_lat = np.cos(lat_r)
    return np.stack([cos_lat * np.cos(lon_r), cos_lat * np.sin(lon_r), np.sin(lat_r)], axis=-1)


def miles_to_chord(miles: float) -> float:
    """Unit-sphere chord length for a great-circle distance (for KD-tree radius queries)."""
    return float(2 * np.sin(miles / (2 * EARTH_RADIUS_MILES)))


def decimate(latlon: np.ndarray, min_step_miles: float) -> np.ndarray:
    """Drop points closer than ``min_step_miles`` (along the line) to the last kept point.

    Keeps both endpoints. Used to bound the size of cached route geometry.
    """
    latlon = np.asarray(latlon, dtype=float)
    if len(latlon) <= 2:
        return latlon
    cum = cumulative_miles(latlon)
    keep, last = [0], 0.0
    for i in range(1, len(latlon) - 1):
        if cum[i] - last >= min_step_miles:
            keep.append(i)
            last = cum[i]
    keep.append(len(latlon) - 1)
    return latlon[keep]
