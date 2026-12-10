"""Parse the OPIS fuel-price CSV into geocoded FuelStation rows (no DB writes)."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from .geo.places import PlaceLookup
from .geo.states import US_STATES
from .models import FuelStation


@dataclass
class LoadResult:
    stations: list[FuelStation] = field(default_factory=list)
    rows_read: int = 0
    duplicates_merged: int = 0
    non_us_skipped: int = 0
    unmatched: list[tuple[str, str]] = field(default_factory=list)

    @property
    def match_rate(self) -> float:
        """Share of unique US stations that received coordinates."""
        total = len(self.stations) + len(self.unmatched)
        return len(self.stations) / total if total else 0.0


def parse_station_rows(rows: Iterable[dict[str, str]], lookup: PlaceLookup) -> LoadResult:
    result = LoadResult()
    best: dict[int, dict[str, str]] = {}
    for row in rows:
        result.rows_read += 1
        row = {k.strip(): (v or "").strip() for k, v in row.items()}
        if row["State"].upper() not in US_STATES:
            result.non_us_skipped += 1
            continue
        opis_id = int(row["OPIS Truckstop ID"])
        current = best.get(opis_id)
        if current is not None:
            result.duplicates_merged += 1
            if Decimal(row["Retail Price"]) >= Decimal(current["Retail Price"]):
                continue
        best[opis_id] = row

    for opis_id, row in best.items():
        coords = lookup.lookup(row["City"], row["State"])
        if coords is None:
            result.unmatched.append((row["City"], row["State"]))
            continue
        result.stations.append(
            FuelStation(
                opis_id=opis_id,
                name=row["Truckstop Name"],
                address=row["Address"],
                city=row["City"],
                state=row["State"].upper(),
                rack_id=int(row["Rack ID"]),
                retail_price=Decimal(row["Retail Price"]),
                lat=coords[0],
                lon=coords[1],
            )
        )
    return result
