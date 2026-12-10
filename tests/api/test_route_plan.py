from unittest.mock import Mock

import pytest

from planner.api.serializers import build_trip_payload
from planner.optimizer import NoFeasiblePlan
from planner.services.errors import (
    InvalidLocation,
    InvalidParameter,
    OutsideServiceArea,
    RoutingUnavailable,
)

URL = "/api/v1/route-plan/"


def test_get_success_shape(api_client, fake_trip_result):
    r = api_client.get(URL, {"start": "Chicago, IL", "finish": "Dallas, TX"})
    body = r.json()
    assert r.status_code == 200
    assert set(body) == {"start", "finish", "summary", "fuel_stops", "route", "map_url", "meta"}
    assert body["summary"]["total_fuel_cost_usd"] == 183.0
    assert body["summary"]["number_of_stops"] == 2
    assert body["summary"]["vehicle"] == {
        "max_range_miles": 500,
        "mpg": 10,
        "tank_gallons": 50.0,
        "start_fuel_pct": 100,
    }
    assert body["start"]["query"] == "Chicago, IL"
    assert body["summary"]["stop_penalty_usd"] == 5.0
    assert body["fuel_stops"][0]["order"] == 1 and body["fuel_stops"][0]["price_per_gallon"] == 3.1
    assert body["meta"]["external_api_calls"] == 1
    assert body["map_url"].startswith("http://testserver/api/v1/route-plan/map/?start=Chicago")
    assert r["X-External-API-Calls"] == "1"
    assert "X-Processing-Time-Ms" in r


def test_post_json_equivalent_to_get(api_client, fake_trip_result):
    r = api_client.post(URL, {"start": "Chicago, IL", "finish": "Dallas, TX"}, format="json")
    assert r.status_code == 200 and r.json()["summary"]["total_fuel_cost_usd"] == 183.0


def test_start_fuel_pct_is_passed_through(api_client, monkeypatch):
    from tests.api.conftest import make_trip_result

    spy = Mock(return_value=make_trip_result())
    monkeypatch.setattr("planner.api.views.plan_trip", spy)
    api_client.get(URL, {"start": "a", "finish": "b", "start_fuel_pct": "25", "stop_penalty_usd": "0"})
    spy.assert_called_once_with("a", "b", start_fuel_pct=25.0, stop_penalty_usd=0.0)


def test_missing_finish_is_400(api_client):
    r = api_client.get(URL, {"start": "Chicago, IL"})
    assert r.status_code == 400 and r.json()["error"] == "invalid_request"
    assert "finish" in r.json()["detail"]


@pytest.mark.parametrize(
    "exc,code",
    [
        (InvalidLocation("x"), "invalid_location"),
        (InvalidParameter("x"), "invalid_parameter"),
        (OutsideServiceArea("x"), "outside_service_area"),
    ],
)
def test_bad_input_errors_return_400(api_client, monkeypatch, exc, code):
    monkeypatch.setattr("planner.api.views.plan_trip", Mock(side_effect=exc))
    r = api_client.get(URL, {"start": "Toronto, ON", "finish": "Dallas, TX"})
    assert r.status_code == 400 and r.json() == {"error": code, "detail": "x"}


def test_infeasible_returns_422(api_client, monkeypatch):
    monkeypatch.setattr("planner.api.views.plan_trip", Mock(side_effect=NoFeasiblePlan(100.0, 700.0)))
    r = api_client.get(URL, {"start": "a", "finish": "b"})
    body = r.json()
    assert r.status_code == 422 and body["error"] == "no_feasible_plan"
    assert (body["gap_start_mile"], body["gap_end_mile"]) == (100.0, 700.0)


def test_routing_error_returns_502(api_client, monkeypatch):
    monkeypatch.setattr("planner.api.views.plan_trip", Mock(side_effect=RoutingUnavailable("x")))
    r = api_client.get(URL, {"start": "a", "finish": "b"})
    assert r.status_code == 502 and r.json()["error"] == "routing_unavailable"


def test_geometry_is_downsampled_and_lon_lat(trip_result_5000_points):
    payload = build_trip_payload(trip_result_5000_points, start_query="a", finish_query="b", map_url="u")
    coords = payload["route"]["geometry"]["coordinates"]
    assert len(coords) <= 1500 and coords[0][0] < 0  # lon first (negative in USA)
    assert coords[0] == [-87.63, 41.88] and coords[-1] == [-96.8, 32.78]  # endpoints kept
    assert payload["route"]["properties"]["points_original"] == 5000


def test_openapi_schema_lists_endpoint(api_client):
    r = api_client.get("/api/schema/", HTTP_ACCEPT="application/json")
    assert r.status_code == 200 and "/api/v1/route-plan/" in r.content.decode()


def test_throttle_ignores_spoofed_forwarded_for(api_client, fake_trip_result, monkeypatch):
    from rest_framework.throttling import AnonRateThrottle

    monkeypatch.setattr(AnonRateThrottle, "THROTTLE_RATES", {"anon": "2/min"})
    codes = [
        api_client.get(URL, {"start": "a", "finish": "b"}, HTTP_X_FORWARDED_FOR=f"10.0.0.{i}").status_code
        for i in range(3)
    ]
    assert codes == [200, 200, 429]
