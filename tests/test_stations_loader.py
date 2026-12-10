import csv
from decimal import Decimal

import pytest
from django.core.management import call_command

from planner.geo.places import PlaceLookup
from planner.models import FuelStation
from planner.stations_loader import parse_station_rows


@pytest.fixture
def place_lookup(fixtures_dir):
    return PlaceLookup.from_csv(fixtures_dir / "places_small.csv")


@pytest.fixture
def station_rows(fixtures_dir):
    with open(fixtures_dir / "stations_small.csv", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_duplicate_ids_keep_lowest_price(place_lookup, station_rows):
    res = parse_station_rows(station_rows, place_lookup)
    by_id = {s.opis_id: s for s in res.stations}
    assert by_id[20].retail_price == Decimal("3.799")
    assert res.duplicates_merged == 1 and res.rows_read == 5


def test_unmatched_cities_are_skipped_and_reported(place_lookup, station_rows):
    res = parse_station_rows(station_rows, place_lookup)
    assert 9 not in {s.opis_id for s in res.stations}
    assert ("Atlantis", "WI") in res.unmatched


def test_non_us_rows_are_skipped_not_unmatched(place_lookup, station_rows):
    res = parse_station_rows(station_rows, place_lookup)
    assert 11 not in {s.opis_id for s in res.stations}
    assert res.non_us_skipped == 1
    assert ("Calgary", "AB") not in res.unmatched


def test_stations_get_coordinates(place_lookup, station_rows):
    s = next(s for s in parse_station_rows(station_rows, place_lookup).stations if s.opis_id == 7)
    assert s.lat == pytest.approx(36.54, abs=0.05)
    assert s.name == "WOODSHED OF BIG CABIN" and s.state == "OK"


@pytest.mark.django_db
def test_command_is_idempotent(fixtures_dir, monkeypatch, place_lookup):
    monkeypatch.setattr("planner.management.commands.load_stations.get_place_lookup", lambda: place_lookup)
    call_command("load_stations", csv=str(fixtures_dir / "stations_small.csv"))
    call_command("load_stations", csv=str(fixtures_dir / "stations_small.csv"))
    assert FuelStation.objects.count() == 2


@pytest.mark.django_db
def test_health_reports_station_count(client):
    FuelStation.objects.create(
        opis_id=1,
        name="A",
        address="",
        city="X",
        state="OK",
        rack_id=1,
        retail_price=Decimal("3.1"),
        lat=35.0,
        lon=-95.0,
    )
    assert client.get("/api/v1/health/").json()["stations_loaded"] == 1
