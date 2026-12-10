"""Offline US place lookup: ("City", "ST") -> (lat, lon), backed by data/us_places.csv."""

import csv
import functools
from pathlib import Path

from django.conf import settings

from .normalize import normalize_place_name


class PlaceLookup:
    def __init__(self, entries: dict[tuple[str, str], tuple[float, float]]):
        self._entries = entries
        # Secondary index without spaces: "MC CALLA" / "MCCALLA", "LA SALLE" / "LASALLE".
        self._compact: dict[tuple[str, str], tuple[float, float]] = {}
        for (state, key), value in entries.items():
            self._compact.setdefault((state, key.replace(" ", "")), value)

    @classmethod
    def from_csv(cls, path: Path) -> "PlaceLookup":
        entries: dict[tuple[str, str], tuple[float, float]] = {}
        with open(path, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                key = (row["state"].strip().upper(), row["name_key"].strip())
                entries.setdefault(key, (float(row["lat"]), float(row["lon"])))
        return cls(entries)

    def __len__(self) -> int:
        return len(self._entries)

    def lookup(self, city: str, state: str) -> tuple[float, float] | None:
        state_code = state.strip().upper()
        key = normalize_place_name(city)
        hit = self._entries.get((state_code, key))
        if hit is None:
            hit = self._compact.get((state_code, key.replace(" ", "")))
        return hit


@functools.cache
def get_place_lookup() -> PlaceLookup:
    return PlaceLookup.from_csv(Path(settings.BASE_DIR) / "data" / "us_places.csv")
