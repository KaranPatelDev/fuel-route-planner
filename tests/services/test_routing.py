import json
import re

import numpy as np
import pytest
import requests
import responses

from planner.services.errors import RoutingUnavailable
from planner.services.geocoding import Location
from planner.services.routing import get_route

NYC = Location("New York, NY", 40.7128, -74.0060, "places")
PHL = Location("Philadelphia, PA", 39.9526, -75.1652, "places")
OSRM = re.compile(r"https://router\.project-osrm\.org/route/v1/driving/.*")
ORS = "https://api.openrouteservice.org/v2/directions/driving-car/geojson"


@pytest.fixture
def osrm_fixture(fixtures_dir):
    return json.loads((fixtures_dir / "osrm_route.json").read_text())


@pytest.fixture
def ors_fixture(fixtures_dir):
    return json.loads((fixtures_dir / "ors_route.json").read_text())


@pytest.fixture
def use_ors(settings):
    settings.FUEL_PLANNER = {**settings.FUEL_PLANNER, "ROUTING_PROVIDER": "ors", "ORS_API_KEY": "k"}


@responses.activate
def test_osrm_is_default_and_parsed(osrm_fixture):
    responses.get(OSRM, json=osrm_fixture)
    route, cached = get_route(NYC, PHL)
    assert not cached and route.provider == "osrm"
    assert route.latlon[0].tolist() == pytest.approx([40.7128, -74.006], abs=1e-2)  # lat first
    assert route.distance_miles == pytest.approx(osrm_fixture["routes"][0]["distance"] / 1609.344)
    assert route.duration_s == pytest.approx(osrm_fixture["routes"][0]["duration"])
    assert "-74.006,40.7128;-75.1652,39.9526" in responses.calls[0].request.url


@responses.activate
def test_ors_route_parsed(use_ors, ors_fixture):
    responses.post(ORS, json=ors_fixture)
    route, cached = get_route(NYC, PHL)
    assert not cached and route.provider == "ors"
    assert route.latlon[0].tolist() == pytest.approx([40.7128, -74.006], abs=1e-2)
    meters = ors_fixture["features"][0]["properties"]["summary"]["distance"]
    assert route.distance_miles == pytest.approx(meters / 1609.344)
    body = json.loads(responses.calls[0].request.body)
    assert body["coordinates"] == [[-74.006, 40.7128], [-75.1652, 39.9526]]
    assert responses.calls[0].request.headers["Authorization"] == "k"


def test_ors_without_key_is_unavailable(settings):
    settings.FUEL_PLANNER = {**settings.FUEL_PLANNER, "ROUTING_PROVIDER": "ors", "ORS_API_KEY": ""}
    with pytest.raises(RoutingUnavailable, match="ORS_API_KEY"):
        get_route(NYC, PHL)


@responses.activate
def test_second_identical_request_hits_cache(osrm_fixture):
    responses.get(OSRM, json=osrm_fixture)
    first, _ = get_route(NYC, PHL)
    second, cached = get_route(NYC, PHL)
    assert cached and len(responses.calls) == 1
    assert second.latlon.tolist() == first.latlon.tolist()
    assert second.distance_miles == first.distance_miles


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(status=429, json={"message": "Too Many Requests"}),
        dict(status=503, body="down"),
        dict(body=requests.ConnectTimeout()),
        dict(status=200, json={"oops": 1}),
        dict(status=200, json={"code": "NoRoute", "routes": []}),
        dict(status=200, body="not json"),
    ],
)
@responses.activate
def test_provider_failures_raise_routing_unavailable(kwargs):
    responses.get(OSRM, **kwargs)
    with pytest.raises(RoutingUnavailable):
        get_route(NYC, PHL)


@responses.activate
def test_failures_are_not_cached(osrm_fixture):
    responses.get(OSRM, status=503, body="down")
    with pytest.raises(RoutingUnavailable):
        get_route(NYC, PHL)
    responses.replace(responses.GET, OSRM, json=osrm_fixture)
    _, cached = get_route(NYC, PHL)
    assert not cached


@pytest.mark.parametrize(
    "payload",
    [
        [1, 2],
        "oops",
        {
            "code": "Ok",
            "routes": [{"distance": 1, "duration": 1, "geometry": {"coordinates": [[-74.0, 40.7], [-75.1]]}}],
        },
        {
            "code": "Ok",
            "routes": [
                {"distance": 1, "duration": 1, "geometry": {"coordinates": [[-74.0, 40.7], [None, None]]}}
            ],
        },
    ],
)
@responses.activate
def test_malformed_route_payload_is_unavailable(payload):
    responses.get(OSRM, json=payload)
    with pytest.raises(RoutingUnavailable):
        get_route(NYC, PHL)


@responses.activate
def test_dense_geometry_is_decimated_before_caching():
    lons = np.linspace(-74.0060, -74.2, 2000)  # ~10 mi with a point every ~26 ft
    coords = [[float(x), 40.7128] for x in lons]
    responses.get(
        OSRM,
        json={
            "code": "Ok",
            "routes": [{"distance": 16093.44, "duration": 600, "geometry": {"coordinates": coords}}],
        },
    )
    route, _ = get_route(NYC, PHL)
    cached, _ = get_route(NYC, PHL)
    assert len(route.latlon) <= 25 and len(cached.latlon) == len(route.latlon)
    assert route.latlon[0].tolist() == [40.7128, -74.006] and route.latlon[-1].tolist() == [40.7128, -74.2]
