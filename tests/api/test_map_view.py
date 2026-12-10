from unittest.mock import Mock

from planner.services.errors import OutsideServiceArea
from tests.api.conftest import make_trip_result

URL = "/api/v1/route-plan/map/"


def test_map_renders(client, fake_trip_result):
    r = client.get(URL, {"start": "Chicago, IL", "finish": "Dallas, TX"})
    html = r.content.decode()
    assert r.status_code == 200 and r["Content-Type"].startswith("text/html")
    assert "leaflet" in html.lower() and 'id="trip-data"' in html
    assert "integrity=" in html  # CDN assets pinned with SRI


def test_map_escapes_station_names(client, monkeypatch):
    result = make_trip_result(stop_name="<script>alert(1)</script>")
    monkeypatch.setattr("planner.api.views.plan_trip", lambda *a, **k: result)
    html = client.get(URL, {"start": "a", "finish": "b"}).content.decode()
    assert "<script>alert(1)</script>" not in html


def test_map_error_is_html_with_same_status(client, monkeypatch):
    monkeypatch.setattr("planner.api.views.plan_trip", Mock(side_effect=OutsideServiceArea("not in USA")))
    r = client.get(URL, {"start": "Toronto, ON", "finish": "Dallas, TX"})
    assert r.status_code == 400 and "not in USA" in r.content.decode()


def test_map_missing_params_is_400(client):
    assert client.get(URL, {"start": "Chicago, IL"}).status_code == 400


def test_map_sends_referrer_to_tile_server(client, fake_trip_result):
    """OSM tile servers block requests without a Referer; Django's default policy strips it."""
    html = client.get(URL, {"start": "a", "finish": "b"}).content.decode()
    assert '<meta name="referrer" content="strict-origin-when-cross-origin">' in html


def test_referrer_policy_header(client, fake_trip_result):
    r = client.get(URL, {"start": "a", "finish": "b"})
    assert r["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_tooltips_do_not_render_labels_as_html(client, fake_trip_result):
    """Leaflet treats string tooltips as HTML; Nominatim labels are third-party data."""
    html = client.get(URL, {"start": "a", "finish": "b"}).content.decode()
    assert 'bindTooltip("Start: "' not in html and 'bindTooltip(textNode("Start: "' in html
