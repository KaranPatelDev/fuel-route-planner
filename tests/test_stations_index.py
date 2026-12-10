import numpy as np
import pytest

from planner.geo.geometry import cumulative_miles, haversine_miles
from tests.helpers import make_index

ROUTE = np.array([[35.0, -100.0], [35.0, -90.0]])  # straight east-west line, ~566 mi


def test_station_near_route_is_included_with_mile_marker():
    [s] = make_index((35.05, -95.0, 3.0)).stations_along_route(ROUTE, cumulative_miles(ROUTE), 10)
    assert s.mile == pytest.approx(haversine_miles(35, -100, 35, -95), abs=1.0)
    assert s.offset_miles == pytest.approx(3.45, abs=0.2)
    assert s.price == 3.0 and s.opis_id == 1


def test_station_far_from_route_is_excluded():
    assert make_index((36.0, -95.0, 3.0)).stations_along_route(ROUTE, cumulative_miles(ROUTE), 10) == []


def test_results_sorted_by_mile():
    idx = make_index((35.0, -92.0, 3.0), (35.0, -98.0, 3.5))
    miles = [s.mile for s in idx.stations_along_route(ROUTE, cumulative_miles(ROUTE), 10)]
    assert miles == sorted(miles) and len(miles) == 2


def test_same_point_stations_keep_cheapest():
    idx = make_index((35.0, -95.0, 3.9), (35.0, -95.0, 3.1))
    [s] = idx.stations_along_route(ROUTE, cumulative_miles(ROUTE), 10)
    assert s.price == 3.1


def test_empty_index_returns_empty():
    assert make_index().stations_along_route(ROUTE, cumulative_miles(ROUTE), 10) == []


@pytest.mark.django_db
def test_from_db_reads_stations():
    from decimal import Decimal

    from planner.models import FuelStation
    from planner.stations_index import StationIndex

    FuelStation.objects.create(
        opis_id=5,
        name="A",
        address="x",
        city="C",
        state="OK",
        rack_id=1,
        retail_price=Decimal("3.25"),
        lat=35.0,
        lon=-95.0,
    )
    idx = StationIndex.from_db()
    assert len(idx) == 1
    [s] = idx.stations_along_route(ROUTE, cumulative_miles(ROUTE), 10)
    assert s.price == pytest.approx(3.25)
