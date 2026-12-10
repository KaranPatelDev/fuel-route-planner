import logging
import time
from urllib.parse import urlencode

from django.shortcuts import render
from django.urls import reverse
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from planner.models import FuelStation
from planner.optimizer import NoFeasiblePlan
from planner.services.errors import (
    InvalidLocation,
    InvalidParameter,
    OutsideServiceArea,
    PlannerError,
    RoutingUnavailable,
)
from planner.services.trip import TripResult, plan_trip

from .serializers import RoutePlanRequestSerializer, build_trip_payload

logger = logging.getLogger("planner.api")

_ERROR_CODES: list[tuple[type[Exception], int, str]] = [
    (InvalidLocation, 400, "invalid_location"),
    (InvalidParameter, 400, "invalid_parameter"),
    (OutsideServiceArea, 400, "outside_service_area"),
    (NoFeasiblePlan, 422, "no_feasible_plan"),
    (RoutingUnavailable, 502, "routing_unavailable"),
]


def error_body(exc: Exception) -> tuple[int, dict]:
    """Map a planning exception to (HTTP status, JSON body)."""
    for exc_type, http_status, code in _ERROR_CODES:
        if isinstance(exc, exc_type):
            body = {"error": code, "detail": str(exc)}
            if isinstance(exc, NoFeasiblePlan):
                body.update(gap_start_mile=exc.gap_start_mile, gap_end_mile=exc.gap_end_mile)
            return http_status, body
    raise exc


def run_plan(request, data) -> tuple[int, dict, TripResult | None, float]:
    """Validate input, plan the trip, and build the payload (shared by the JSON and map views)."""
    started = time.perf_counter()
    serializer = RoutePlanRequestSerializer(data=data)
    if not serializer.is_valid():
        return 400, {"error": "invalid_request", "detail": serializer.errors}, None, started
    v = serializer.validated_data
    try:
        result = plan_trip(
            v["start"],
            v["finish"],
            start_fuel_pct=v.get("start_fuel_pct"),
            stop_penalty_usd=v.get("stop_penalty_usd"),
        )
    except (PlannerError, NoFeasiblePlan) as exc:
        http_status, body = error_body(exc)
        logger.info("route_plan rejected start=%r finish=%r error=%s", v["start"], v["finish"], body["error"])
        return http_status, body, None, started

    query = urlencode(
        {
            k: data[k]
            for k in ("start", "finish", "start_fuel_pct", "stop_penalty_usd")
            if data.get(k) not in (None, "")
        }
    )
    map_url = request.build_absolute_uri(reverse("route-plan") + "map/?" + query)
    payload = build_trip_payload(result, start_query=v["start"], finish_query=v["finish"], map_url=map_url)
    logger.info(
        "route_plan start=%r finish=%r miles=%.1f stops=%d cost=%.2f calls=%d cached=%s total_ms=%.1f",
        v["start"],
        v["finish"],
        result.route.distance_miles,
        len(result.plan.stops),
        result.plan.total_cost,
        result.external_api_calls,
        result.route_cached,
        result.timings_ms["total"],
    )
    return 200, payload, result, started


def _respond(http_status: int, body: dict, result: TripResult | None, started: float) -> Response:
    response = Response(body, status=http_status)
    response["X-Processing-Time-Ms"] = f"{(time.perf_counter() - started) * 1000:.1f}"
    if result is not None:
        response["X-External-API-Calls"] = str(result.external_api_calls)
    return response


_EXAMPLE = {
    "summary": {"total_distance_miles": 961.5, "total_fuel_cost_usd": 141.07, "number_of_stops": 1},
    "fuel_stops": [
        {"order": 1, "name": "PILOT #1", "city": "Joplin", "state": "MO", "price_per_gallon": 3.019}
    ],
    "meta": {"external_api_calls": 1, "route_cached": False},
}


class RoutePlanView(APIView):
    """Cheapest fuel stops between two US locations (500 mi range, 10 MPG)."""

    @extend_schema(
        parameters=[
            OpenApiParameter("start", str, required=True, description="'City, ST', 'lat,lon', or address"),
            OpenApiParameter("finish", str, required=True, description="'City, ST', 'lat,lon', or address"),
            OpenApiParameter("start_fuel_pct", float, required=False, description="Default 100"),
            OpenApiParameter(
                "stop_penalty_usd", float, required=False, description="Default 5; 0 = pure cheapest fuel"
            ),
        ],
        examples=[OpenApiExample("Chicago to Dallas (trimmed)", value=_EXAMPLE, response_only=True)],
        responses={200: dict, 400: dict, 422: dict, 502: dict},
    )
    def get(self, request):
        return _respond(*run_plan(request, request.query_params.dict()))

    @extend_schema(
        request=RoutePlanRequestSerializer,
        examples=[OpenApiExample("Chicago to Dallas (trimmed)", value=_EXAMPLE, response_only=True)],
        responses={200: dict, 400: dict, 422: dict, 502: dict},
    )
    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        return _respond(*run_plan(request, data))


class RoutePlanMapView(APIView):
    """Same inputs as the JSON endpoint, rendered as an interactive Leaflet map."""

    @extend_schema(exclude=True)
    def get(self, request):
        http_status, body, _, _ = run_plan(request, request.query_params.dict())
        if http_status != 200:
            detail = body.get("detail")
            message = detail if isinstance(detail, str) else "Both 'start' and 'finish' are required."
            return render(request, "planner/map.html", {"message": message}, status=http_status)
        return render(request, "planner/map.html", {"payload": body})


class HealthView(APIView):
    """Liveness probe used by the hosting platform."""

    throttle_classes: list = []

    @extend_schema(responses={200: dict})
    def get(self, request):
        return Response({"status": "ok", "stations_loaded": FuelStation.objects.count()})
