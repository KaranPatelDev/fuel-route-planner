"""Turn user input into coordinates, offline whenever possible.

Accepted inputs, tried in order:
1. ``"lat,lon"`` decimal coordinates            -> no network
2. ``"City, ST"`` found in the Census place list -> no network
3. anything else -> one Nominatim (OpenStreetMap) search, restricted to the US
"""

import hashlib
import logging
import re
from dataclasses import dataclass
from typing import Literal

import requests
from django.conf import settings
from django.core.cache import cache

from planner.geo.outline import point_in_us
from planner.geo.places import get_place_lookup
from planner.geo.states import LOWER48_STATES

from .errors import InvalidLocation, OutsideServiceArea, RoutingUnavailable

logger = logging.getLogger(__name__)

_COORDS = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
_CITY_STATE = re.compile(r"^\s*(.+?)\s*,\s*([A-Za-z]{2})\s*$")
_FORMAT_HINT = "Use 'City, ST' (e.g. 'Dallas, TX') or 'lat,lon' (e.g. '32.78,-96.80')."

LOWER48_BBOX = (24.4, 49.5, -125.0, -66.9)  # min_lat, max_lat, min_lon, max_lon


@dataclass(frozen=True)
class Location:
    label: str
    lat: float
    lon: float
    source: Literal["coords", "places", "geocoder"]
    from_cache: bool = False  # geocoder answer served from cache (no external call)


def in_lower48(lat: float, lon: float) -> bool:
    min_lat, max_lat, min_lon, max_lon = LOWER48_BBOX
    return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon


def resolve_location(text: str) -> Location:
    text = (text or "").strip()
    if not text:
        raise InvalidLocation(f"Location is empty. {_FORMAT_HINT}")

    if match := _COORDS.match(text):
        lat, lon = float(match.group(1)), float(match.group(2))
        if not in_lower48(lat, lon):
            if in_lower48(lon, lat):
                raise InvalidLocation(f"Coordinates look swapped; use 'lat,lon'. {_FORMAT_HINT}")
            raise OutsideServiceArea(f"'{text}' is outside the contiguous United States.")
        if not point_in_us(lat, lon):  # the bounding box also covers parts of Canada and Mexico
            raise OutsideServiceArea(f"'{text}' is outside the contiguous United States.")
        return Location(label=f"{lat:.5f},{lon:.5f}", lat=lat, lon=lon, source="coords")

    if match := _CITY_STATE.match(text):
        city, state = match.group(1), match.group(2).upper()
        if state not in LOWER48_STATES:
            raise OutsideServiceArea(f"'{state}' is not a contiguous-US state code. {_FORMAT_HINT}")
        if coords := get_place_lookup().lookup(city, state):
            return Location(label=f"{city.title()}, {state}", lat=coords[0], lon=coords[1], source="places")

    return _geocode(text)


def _geocode(text: str) -> Location:
    cfg = settings.FUEL_PLANNER
    normalized = " ".join(text.lower().split())
    key = "geo:v1:" + hashlib.sha1(normalized.encode()).hexdigest()
    if (hit := cache.get(key)) is not None:
        return Location(
            label=hit["label"], lat=hit["lat"], lon=hit["lon"], source="geocoder", from_cache=True
        )
    try:
        response = requests.get(
            cfg["GEOCODER_URL"],
            params={"q": text, "format": "jsonv2", "countrycodes": "us", "limit": 1},
            headers={"User-Agent": cfg["HTTP_USER_AGENT"]},
            timeout=cfg["HTTP_TIMEOUT_S"],
        )
        response.raise_for_status()
        results = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("geocoder failed for %r: %s", text, exc)
        raise RoutingUnavailable(
            "The geocoding service is unavailable. Try 'City, ST' or 'lat,lon'."
        ) from exc

    if not isinstance(results, list):
        logger.warning("unexpected geocoder payload for %r: %s", text, str(results)[:300])
        raise RoutingUnavailable("The geocoding service returned an invalid response.")
    if not results:
        raise InvalidLocation(f"Could not find '{text}'. {_FORMAT_HINT}")
    try:
        top = results[0]
        lat, lon = float(top["lat"]), float(top["lon"])
        label = str(top.get("display_name") or text)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        logger.warning("unexpected geocoder result for %r: %s", text, str(results)[:300])
        raise RoutingUnavailable("The geocoding service returned an invalid response.") from exc
    if not in_lower48(lat, lon):
        raise OutsideServiceArea(f"'{text}' resolved outside the contiguous United States.")
    cache.set(key, {"label": label, "lat": lat, "lon": lon}, cfg["ROUTE_CACHE_TTL_S"])
    return Location(label=label, lat=lat, lon=lon, source="geocoder")
