"""End-to-end trip planning: resolve inputs -> one routing call -> corridor -> optimizer."""

import time
from dataclasses import dataclass

import numpy as np
from django.conf import settings

from planner.geo.geometry import cumulative_miles, haversine_miles
from planner.optimizer import FuelPlan, plan_fuel_stops
from planner.stations_index import get_station_index

from .errors import InvalidParameter
from .geocoding import Location, resolve_location
from .routing import Route, get_route

SAME_PLACE_MILES = 0.1


@dataclass(frozen=True)
class TripResult:
    start: Location
    finish: Location
    route: Route
    plan: FuelPlan
    start_fuel_pct: float
    stop_penalty_usd: float
    corridor_station_count: int
    external_api_calls: int
    route_cached: bool
    timings_ms: dict[str, float]


MAX_STOP_PENALTY_USD = 1000.0


def plan_trip(
    start_text: str,
    finish_text: str,
    *,
    start_fuel_pct: float | None = None,
    stop_penalty_usd: float | None = None,
) -> TripResult:
    cfg = settings.FUEL_PLANNER
    pct = cfg["DEFAULT_START_FUEL_PCT"] if start_fuel_pct is None else float(start_fuel_pct)
    if not 0 < pct <= 100:
        raise InvalidParameter("start_fuel_pct must be greater than 0 and at most 100.")
    penalty = cfg["STOP_PENALTY_USD"] if stop_penalty_usd is None else float(stop_penalty_usd)
    if not 0 <= penalty <= MAX_STOP_PENALTY_USD:
        raise InvalidParameter(f"stop_penalty_usd must be between 0 and {MAX_STOP_PENALTY_USD:.0f}.")

    timings: dict[str, float] = {}
    t0 = last = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal last
        now = time.perf_counter()
        timings[name] = round((now - last) * 1000, 1)
        last = now

    start = resolve_location(start_text)
    finish = resolve_location(finish_text)
    calls = sum(loc.source == "geocoder" and not loc.from_cache for loc in (start, finish))
    lap("geocode")

    if haversine_miles(start.lat, start.lon, finish.lat, finish.lon) < SAME_PLACE_MILES:
        route = Route(
            latlon=np.array([[start.lat, start.lon], [finish.lat, finish.lon]]),
            distance_miles=0.0,
            duration_s=0.0,
            provider="none",
        )
        cached = True
    else:
        route, cached = get_route(start, finish)
        calls += 0 if cached else 1
    lap("route")

    # Mile markers along the polyline, scaled so the last one equals the provider's road distance.
    route_cum = cumulative_miles(route.latlon)
    if route_cum[-1] > 0:
        route_cum = route_cum * (route.distance_miles / route_cum[-1])
    stations = get_station_index().stations_along_route(route.latlon, route_cum, cfg["CORRIDOR_MILES"])
    lap("corridor")

    plan = plan_fuel_stops(
        stations,
        route.distance_miles,
        max_range_miles=cfg["MAX_RANGE_MILES"],
        mpg=cfg["MPG"],
        start_fuel_miles=pct / 100 * cfg["MAX_RANGE_MILES"],
        stop_penalty_usd=penalty,
    )
    lap("optimize")
    timings["total"] = round((time.perf_counter() - t0) * 1000, 1)

    return TripResult(
        start=start,
        finish=finish,
        route=route,
        plan=plan,
        start_fuel_pct=pct,
        stop_penalty_usd=penalty,
        corridor_station_count=len(stations),
        external_api_calls=calls,
        route_cached=cached,
        timings_ms=timings,
    )
