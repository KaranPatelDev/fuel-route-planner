"""Is a point on contiguous-US land? Even-odd ray casting against the Census nation outline.

The lower-48 bounding box also covers southern Canada and northern Mexico, so raw coordinates
need this check. Data: data/us_outline.json, built by scripts/build_us_outline.py.
"""

import functools
import json
from pathlib import Path

import numpy as np
from django.conf import settings


@functools.cache
def _rings() -> list[tuple[tuple[float, float, float, float], np.ndarray, np.ndarray]]:
    data = json.loads((Path(settings.BASE_DIR) / "data" / "us_outline.json").read_text())
    rings = []
    for ring in data["rings"]:
        pts = np.asarray(ring, dtype=float)
        xs, ys = pts[:, 0], pts[:, 1]
        rings.append(((xs.min(), ys.min(), xs.max(), ys.max()), xs, ys))
    return rings


def point_in_us(lat: float, lon: float) -> bool:
    inside = False
    for (min_x, min_y, max_x, max_y), xs, ys in _rings():
        if not (min_x <= lon <= max_x and min_y <= lat <= max_y):
            continue
        xj, yj = np.roll(xs, 1), np.roll(ys, 1)
        straddles = (ys > lat) != (yj > lat)
        with np.errstate(divide="ignore", invalid="ignore"):
            x_cross = (xj - xs) * (lat - ys) / (yj - ys) + xs
        if np.count_nonzero(straddles & (lon < x_cross)) % 2:
            inside = not inside
    return inside
