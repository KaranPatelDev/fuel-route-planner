import re

import pytest
import requests
import responses

from planner.services.errors import InvalidLocation, OutsideServiceArea, RoutingUnavailable
from planner.services.geocoding import in_lower48, resolve_location

NOMINATIM = re.compile(r"https://nominatim\.openstreetmap\.org/search.*")


def test_coordinates_input():
    loc = resolve_location("40.7128, -74.0060")
    assert (loc.source, loc.lat, loc.lon) == ("coords", 40.7128, -74.006)


def test_swapped_coordinates_rejected():
    with pytest.raises(InvalidLocation, match="swapped"):
        resolve_location("-74.0060,40.7128")


def test_city_state_offline_makes_no_http_call(place_lookup_fixture):
    with responses.RequestsMock():  # any real request would raise
        loc = resolve_location("Big Cabin, OK")
    assert loc.source == "places" and loc.label == "Big Cabin, OK"


def test_non_us_state_code_rejected(place_lookup_fixture):
    with pytest.raises(OutsideServiceArea):
        resolve_location("Toronto, ON")


def test_coordinates_outside_usa_rejected():
    with pytest.raises(OutsideServiceArea):
        resolve_location("51.5,-0.12")


def test_empty_input_rejected():
    with pytest.raises(InvalidLocation):
        resolve_location("   ")


@responses.activate
def test_free_text_uses_geocoder_once(place_lookup_fixture):
    responses.get(
        NOMINATIM,
        json=[{"lat": "38.8977", "lon": "-77.0365", "display_name": "White House, Washington, DC, USA"}],
    )
    loc = resolve_location("1600 Pennsylvania Ave NW Washington")
    assert loc.source == "geocoder" and len(responses.calls) == 1
    assert loc.lat == pytest.approx(38.8977)
    assert "countrycodes=us" in responses.calls[0].request.url
    assert responses.calls[0].request.headers["User-Agent"].startswith("fuel-route-planner")


@responses.activate
def test_city_state_not_in_offline_data_falls_back_to_geocoder(place_lookup_fixture):
    responses.get(NOMINATIM, json=[{"lat": "36.17", "lon": "-115.14", "display_name": "Las Vegas, NV"}])
    loc = resolve_location("Las Vegas, NV")
    assert loc.source == "geocoder"


@responses.activate
def test_unknown_free_text_is_invalid(place_lookup_fixture):
    responses.get(NOMINATIM, json=[])
    with pytest.raises(InvalidLocation, match="City, ST"):
        resolve_location("qwxzy nowhere")


@responses.activate
def test_geocoder_down_raises_unavailable(place_lookup_fixture):
    responses.get(NOMINATIM, body=requests.ConnectionError("boom"))
    with pytest.raises(RoutingUnavailable):
        resolve_location("some free text")


@responses.activate
def test_geocoder_result_outside_lower48_rejected(place_lookup_fixture):
    responses.get(NOMINATIM, json=[{"lat": "61.2", "lon": "-149.9", "display_name": "Anchorage, AK"}])
    with pytest.raises(OutsideServiceArea):
        resolve_location("Anchorage Alaska")


def test_in_lower48():
    assert in_lower48(39.0, -98.0) and not in_lower48(61.2, -149.9) and not in_lower48(21.3, -157.8)


@pytest.mark.parametrize("text", ["43.65,-79.38", "25.67,-100.31", "42.30,-83.02"])
def test_foreign_coordinates_inside_bbox_rejected(text):
    with pytest.raises(OutsideServiceArea):
        resolve_location(text)


@pytest.mark.parametrize(
    "payload",
    [
        {"error": "Unable to geocode"},
        [{"display_name": "no coordinates"}],
        "oops",
        [{"lat": "x", "lon": "1"}],
    ],
)
@responses.activate
def test_malformed_geocoder_payload_is_unavailable(place_lookup_fixture, payload):
    responses.get(NOMINATIM, json=payload)
    with pytest.raises(RoutingUnavailable):
        resolve_location("some free text")


@responses.activate
def test_geocoder_results_are_cached(place_lookup_fixture):
    responses.get(NOMINATIM, json=[{"lat": "38.8977", "lon": "-77.0365", "display_name": "White House"}])
    first = resolve_location("1600 Pennsylvania Ave NW Washington")
    second = resolve_location("  1600 pennsylvania ave nw washington ")
    assert len(responses.calls) == 1
    assert not first.from_cache and second.from_cache
    assert (second.lat, second.lon) == (first.lat, first.lon)
