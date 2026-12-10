"""Shared builders for tests."""

from planner.stations_index import RouteStation, StationIndex


def make_index(*rows: tuple[float, float, float]) -> StationIndex:
    """rows = (lat, lon, price); opis_id is the 1-based position."""
    return StationIndex(
        [
            dict(opis_id=i, name=f"S{i}", address="", city="C", state="OK", retail_price=p, lat=lat, lon=lon)
            for i, (lat, lon, p) in enumerate(rows, 1)
        ]
    )


_counter = iter(range(1, 10**9))


def st(mile: float, price: float) -> RouteStation:
    return RouteStation(
        opis_id=next(_counter),
        name="",
        address="",
        city="",
        state="",
        lat=0.0,
        lon=0.0,
        price=price,
        mile=mile,
        offset_miles=0.0,
    )
