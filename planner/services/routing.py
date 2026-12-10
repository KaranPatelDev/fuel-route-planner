"""Driving route between two points: exactly one HTTP call, cached per (provider, start, end).

Providers (``settings.FUEL_PLANNER["ROUTING_PROVIDER"]``):
* ``osrm`` (default) - public OSRM server, free, no API key.
* ``ors``            - OpenRouteService, free tier, needs ``ORS_API_KEY``.
There is deliberately no automatic failover, so a request never makes more than one routing call.
"""

import logging
from dataclasses import dataclass

import numpy as np
import requests
from django.conf import settings
from django.core.cache import cache

from planner.geo.geometry import decimate

from .errors import RoutingUnavailable
from .geocoding import Location

logger = logging.getLogger(__name__)

METERS_PER_MILE = 1609.344
ORS_URL = "https://api.openrouteservice.org/v2/directions/driving-car/geojson"
# Cached/returned geometry keeps at most one point per this many miles (bounds cache memory).
ROUTE_MIN_STEP_MILES = 0.5


@dataclass(frozen=True)
class Route:
    latlon: np.ndarray  # shape (N, 2), [lat, lon]
    distance_miles: float
    duration_s: float
    provider: str


def get_route(start: Location, end: Location) -> tuple[Route, bool]:
    """Return ``(route, from_cache)``."""
    cfg = settings.FUEL_PLANNER
    provider = cfg["ROUTING_PROVIDER"]
    key = f"route:v1:{provider}:{start.lat:.4f},{start.lon:.4f}:{end.lat:.4f},{end.lon:.4f}"

    if (hit := cache.get(key)) is not None:
        return _route_from_cache(hit), True

    if provider == "ors":
        route = _fetch_ors(start, end, cfg)
    elif provider == "osrm":
        route = _fetch_osrm(start, end, cfg)
    else:
        raise RoutingUnavailable(f"Unknown ROUTING_PROVIDER '{provider}'")

    cache.set(
        key,
        {
            "latlon": route.latlon,
            "distance_miles": route.distance_miles,
            "duration_s": route.duration_s,
            "provider": route.provider,
        },
        cfg["ROUTE_CACHE_TTL_S"],
    )
    return route, False


def _route_from_cache(data: dict) -> Route:
    return Route(
        latlon=np.asarray(data["latlon"], dtype=float),
        distance_miles=data["distance_miles"],
        duration_s=data["duration_s"],
        provider=data["provider"],
    )


def _request(method: str, url: str, cfg: dict, **kwargs) -> dict:
    try:
        response = requests.request(method, url, timeout=cfg["HTTP_TIMEOUT_S"], **kwargs)
    except requests.RequestException as exc:
        logger.warning("routing request failed: %s", exc)
        raise RoutingUnavailable("The routing service did not respond.") from exc
    if not response.ok:
        logger.warning("routing HTTP %s: %s", response.status_code, response.text[:300])
        raise RoutingUnavailable(f"The routing service returned HTTP {response.status_code}.")
    try:
        return response.json()
    except ValueError as exc:
        raise RoutingUnavailable("The routing service returned an invalid response.") from exc


def _to_route(lonlat: list, meters: float, seconds: float, provider: str) -> Route:
    try:
        coords = np.asarray(lonlat, dtype=float)
    except (TypeError, ValueError) as exc:
        raise RoutingUnavailable("The routing service returned malformed geometry.") from exc
    if coords.ndim != 2 or coords.shape[0] < 2 or coords.shape[1] < 2 or not np.isfinite(coords).all():
        raise RoutingUnavailable("The routing service returned an empty or malformed route.")
    return Route(
        latlon=decimate(coords[:, 1::-1], ROUTE_MIN_STEP_MILES),
        distance_miles=float(meters) / METERS_PER_MILE,
        duration_s=float(seconds),
        provider=provider,
    )


def _fetch_osrm(start: Location, end: Location, cfg: dict) -> Route:
    url = f"{cfg['OSRM_BASE_URL']}/route/v1/driving/{start.lon},{start.lat};{end.lon},{end.lat}"
    data = _request(
        "GET",
        url,
        cfg,
        params={"overview": "full", "geometries": "geojson"},
        headers={"User-Agent": cfg["HTTP_USER_AGENT"]},
    )
    try:
        if not isinstance(data, dict) or data.get("code") != "Ok":
            raise KeyError(data.get("code"))
        best = data["routes"][0]
        return _to_route(best["geometry"]["coordinates"], best["distance"], best["duration"], "osrm")
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        logger.warning("unexpected OSRM payload: %s", str(data)[:300])
        raise RoutingUnavailable("No drivable route was found between these locations.") from exc


def _fetch_ors(start: Location, end: Location, cfg: dict) -> Route:
    if not cfg["ORS_API_KEY"]:
        raise RoutingUnavailable("ORS_API_KEY not configured")
    data = _request(
        "POST",
        ORS_URL,
        cfg,
        json={"coordinates": [[start.lon, start.lat], [end.lon, end.lat]]},
        headers={"Authorization": cfg["ORS_API_KEY"], "User-Agent": cfg["HTTP_USER_AGENT"]},
    )
    try:
        feature = data["features"][0]
        summary = feature["properties"]["summary"]
        return _to_route(feature["geometry"]["coordinates"], summary["distance"], summary["duration"], "ors")
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        logger.warning("unexpected ORS payload: %s", str(data)[:300])
        raise RoutingUnavailable("No drivable route was found between these locations.") from exc
