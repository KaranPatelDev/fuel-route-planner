"""Gunicorn settings (used by the Docker image)."""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
timeout = 30
accesslog = "-"


def post_worker_init(worker):
    """Load the place list and station index before the first request, not during it."""
    from planner.geo.places import get_place_lookup
    from planner.stations_index import get_station_index

    get_place_lookup()
    get_station_index()
