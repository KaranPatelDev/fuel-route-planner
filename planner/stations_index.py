"""In-memory index of fuel stations with fast "which stations are near this route?" queries.

The station table is small (~6.4k rows) and static, so it is loaded once per process into
numpy arrays; each request only builds a KD-tree over the (densified) route polyline.
"""

import functools
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .geo.geometry import densify, haversine_miles, miles_to_chord, to_unit_xyz

MILES_PER_DEGREE_LAT = 69.0


@dataclass(frozen=True, slots=True)
class RouteStation:
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    lat: float
    lon: float
    price: float
    mile: float  # distance from the route start to the closest route point
    offset_miles: float  # straight-line distance from the route to the station


class StationIndex:
    def __init__(self, records: Sequence[dict]):
        self._records = list(records)
        self._lat = np.array([r["lat"] for r in self._records], dtype=float)
        self._lon = np.array([r["lon"] for r in self._records], dtype=float)
        self._price = np.array([float(r["retail_price"]) for r in self._records], dtype=float)
        self._xyz = to_unit_xyz(self._lat, self._lon) if self._records else np.empty((0, 3))

    @classmethod
    def from_db(cls) -> "StationIndex":
        from .models import FuelStation

        fields = ("opis_id", "name", "address", "city", "state", "retail_price", "lat", "lon")
        return cls(list(FuelStation.objects.values(*fields)))

    def __len__(self) -> int:
        return len(self._records)

    def stations_along_route(
        self, route_latlon: np.ndarray, route_cum: np.ndarray, corridor_miles: float
    ) -> list[RouteStation]:
        """Stations within ``corridor_miles`` of the route, sorted by mile marker."""
        if not self._records or len(route_latlon) == 0:
            return []

        # 1. Cheap bounding-box prefilter.
        pad_lat = corridor_miles / MILES_PER_DEGREE_LAT
        mean_lat = float(np.mean(route_latlon[:, 0]))
        pad_lon = pad_lat / max(np.cos(np.radians(mean_lat)), 0.1)
        in_box = (
            (self._lat >= route_latlon[:, 0].min() - pad_lat)
            & (self._lat <= route_latlon[:, 0].max() + pad_lat)
            & (self._lon >= route_latlon[:, 1].min() - pad_lon)
            & (self._lon <= route_latlon[:, 1].max() + pad_lon)
        )
        candidates = np.flatnonzero(in_box)
        if len(candidates) == 0:
            return []

        # 2-3. Nearest densified route vertex for every candidate, within the corridor.
        dense, dense_cum = densify(route_latlon, route_cum, step_miles=0.5)
        tree = cKDTree(to_unit_xyz(dense[:, 0], dense[:, 1]))
        dist, vertex = tree.query(self._xyz[candidates], distance_upper_bound=miles_to_chord(corridor_miles))
        hit = np.isfinite(dist)
        candidates, vertex = candidates[hit], vertex[hit]

        # 4. Mile marker + offset.
        offsets = haversine_miles(
            self._lat[candidates], self._lon[candidates], dense[vertex, 0], dense[vertex, 1]
        )
        offsets = np.atleast_1d(offsets)

        # 5. One station per exact location: the cheapest (ties -> lowest opis_id).
        best: dict[tuple[float, float], RouteStation] = {}
        for i, v, off in zip(candidates, vertex, offsets, strict=True):
            r = self._records[i]
            station = RouteStation(
                opis_id=int(r["opis_id"]),
                name=r["name"],
                address=r["address"],
                city=r["city"],
                state=r["state"],
                lat=float(self._lat[i]),
                lon=float(self._lon[i]),
                price=float(self._price[i]),
                mile=float(dense_cum[v]),
                offset_miles=float(off),
            )
            key = (station.lat, station.lon)
            current = best.get(key)
            if current is None or (station.price, station.opis_id) < (current.price, current.opis_id):
                best[key] = station
        return sorted(best.values(), key=lambda s: (s.mile, s.price, s.opis_id))


@functools.cache
def get_station_index() -> StationIndex:
    return StationIndex.from_db()


def reset_station_index() -> None:
    get_station_index.cache_clear()
