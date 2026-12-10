"""Request validation and the JSON response shape for route plans."""

from django.conf import settings
from rest_framework import serializers

from planner.services.trip import TripResult


class RoutePlanRequestSerializer(serializers.Serializer):
    start = serializers.CharField(max_length=200, help_text="'City, ST', 'lat,lon', or an address")
    finish = serializers.CharField(max_length=200, help_text="'City, ST', 'lat,lon', or an address")
    start_fuel_pct = serializers.FloatField(
        required=False, help_text="Fuel in the tank at departure, percent (default 100)"
    )
    stop_penalty_usd = serializers.FloatField(
        required=False,
        help_text="Cost per extra stop used to avoid tiny top-ups (default 5; 0 = pure cheapest fuel)",
    )


def _downsample(latlon, max_points: int) -> list[list[float]]:
    """GeoJSON [lon, lat] pairs, at most ``max_points``, always keeping both endpoints."""
    n = len(latlon)
    if n <= max_points:
        idx = range(n)
    else:
        step = (n - 1) / (max_points - 1)
        idx = sorted({round(i * step) for i in range(max_points)})
    return [[round(float(latlon[i][1]), 5), round(float(latlon[i][0]), 5)] for i in idx]


def build_trip_payload(
    result: TripResult, *, start_query: str, finish_query: str, map_url: str, max_geometry_points: int = 1500
) -> dict:
    cfg = settings.FUEL_PLANNER
    plan = result.plan
    coords = _downsample(result.route.latlon, max_geometry_points)

    def place(query, loc):
        return {"query": query, "label": loc.label, "lat": round(loc.lat, 5), "lon": round(loc.lon, 5)}

    return {
        "start": place(start_query, result.start),
        "finish": place(finish_query, result.finish),
        "summary": {
            "total_distance_miles": round(result.route.distance_miles, 1),
            "estimated_duration_hours": round(result.route.duration_s / 3600, 1),
            "vehicle": {
                "max_range_miles": cfg["MAX_RANGE_MILES"],
                "mpg": cfg["MPG"],
                "tank_gallons": cfg["MAX_RANGE_MILES"] / cfg["MPG"],
                "start_fuel_pct": result.start_fuel_pct,
            },
            "total_gallons_used": round(plan.total_gallons_used, 2),
            "total_gallons_purchased": round(plan.total_gallons_purchased, 2),
            "total_fuel_cost_usd": round(plan.total_cost, 2),
            "number_of_stops": len(plan.stops),
            "stop_penalty_usd": result.stop_penalty_usd,
        },
        "fuel_stops": [
            {
                "order": i,
                "opis_id": stop.station.opis_id,
                "name": stop.station.name,
                "address": stop.station.address,
                "city": stop.station.city,
                "state": stop.station.state,
                "lat": round(stop.station.lat, 5),
                "lon": round(stop.station.lon, 5),
                "price_per_gallon": round(stop.station.price, 3),
                "mile_marker": round(stop.station.mile, 1),
                "detour_miles": round(stop.station.offset_miles, 1),
                "gallons_purchased": round(stop.gallons, 2),
                "cost_usd": round(stop.cost, 2),
            }
            for i, stop in enumerate(plan.stops, 1)
        ],
        "route": {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": coords},
            "properties": {
                "provider": result.route.provider,
                "points_returned": len(coords),
                "points_original": len(result.route.latlon),
            },
        },
        "map_url": map_url,
        "meta": {
            "external_api_calls": result.external_api_calls,
            "route_cached": result.route_cached,
            "corridor_stations_considered": result.corridor_station_count,
            "timings_ms": result.timings_ms,
        },
    }
