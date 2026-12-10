# Fuel Route Planner API

A Django REST API that takes a start and finish anywhere in the contiguous USA and returns the driving route, the most cost-effective fuel stops for a truck with a **500-mile range at 10 MPG**, the total fuel cost, and an interactive map.

- **One external API call per request**, made only for the route itself. Station and city coordinates are resolved offline, and repeated routes come from a cache with zero calls.
- **Fast:** about 20–200 ms of server time for a cached route, plus about 1 second for the routing call on a new route.
- **Free and keyless:** routing uses the public OSRM server and maps use OpenStreetMap tiles. Clone and run it without signing up for anything.

```
GET /api/v1/route-plan/?start=New York, NY&finish=Los Angeles, CA
→ 2,810.5 mi · 6 fuel stops · $705.60 · external_api_calls: 1
```

![Route map: New York to Los Angeles](docs/map-ny-la.jpg)

---

## Quick start

**Local (Python 3.13+)**

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env
python manage.py migrate && python manage.py load_stations
python manage.py runserver
```

**Docker** (the station database is built into the image)

```bash
docker build -t fuel-route-planner .
docker run -p 8000:8000 -e DJANGO_SECRET_KEY=change-me -e DJANGO_ALLOWED_HOSTS=localhost \
  -e SECURE_SSL_REDIRECT=0 fuel-route-planner
```

Then open:

- JSON: <http://localhost:8000/api/v1/route-plan/?start=Chicago,%20IL&finish=Dallas,%20TX>
- Map: <http://localhost:8000/api/v1/route-plan/map/?start=Chicago,%20IL&finish=Dallas,%20TX>
- Swagger docs: <http://localhost:8000/api/docs/>

**Tests:** `pytest` runs 131 tests in about 10 seconds. All HTTP is mocked, so no network is needed.

**Postman:** import `postman/FuelRoutePlanner.postman_collection.json` (set `base_url`).

---

## API

### `GET /api/v1/route-plan/` (or `POST` with a JSON body)

| Parameter | Required | Description |
|---|---|---|
| `start`, `finish` | yes | `City, ST` (e.g. `Dallas, TX`), `lat,lon` (e.g. `32.78,-96.80`), or a free-text address |
| `start_fuel_pct` | no | Fuel in the tank at departure, `0 < pct ≤ 100`. Default `100` |
| `stop_penalty_usd` | no | Cost assigned to each stop (see *Optimizer*). Default `5`; `0` gives the pure cheapest plan |

Response (trimmed, from a real Chicago → Dallas request):

```json
{
  "start":  {"query": "Chicago, IL", "label": "Chicago, IL", "lat": 41.83705, "lon": -87.68494},
  "finish": {"query": "Dallas, TX", "label": "Dallas, TX", "lat": 32.79333, "lon": -96.76651},
  "summary": {
    "total_distance_miles": 961.5, "estimated_duration_hours": 17.1,
    "vehicle": {"max_range_miles": 500, "mpg": 10, "tank_gallons": 50.0, "start_fuel_pct": 100},
    "total_gallons_used": 96.15, "total_gallons_purchased": 46.15,
    "total_fuel_cost_usd": 133.37, "number_of_stops": 2, "stop_penalty_usd": 5.0
  },
  "fuel_stops": [
    {"order": 1, "name": "HUCKS FOOD & FUEL #379", "city": "Marion", "state": "IL",
     "price_per_gallon": 2.929, "mile_marker": 313.2, "gallons_purchased": 30.04, "cost_usd": 88.0, "...": "..."},
    {"order": 2, "name": "EXTRA MILE TRUCK STOP", "city": "Hooks", "state": "TX",
     "price_per_gallon": 2.817, "mile_marker": 800.4, "gallons_purchased": 16.1, "cost_usd": 45.37, "...": "..."}
  ],
  "route": {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[-87.68494, 41.83705], "..."]}},
  "map_url": "http://localhost:8000/api/v1/route-plan/map/?start=Chicago%2C+IL&finish=Dallas%2C+TX",
  "meta": {"external_api_calls": 1, "route_cached": false, "corridor_stations_considered": 86,
           "timings_ms": {"geocode": 0.2, "route": 1097.7, "corridor": 35.4, "optimize": 14.3, "total": 1147.7}}
}
```

Each stop also includes `opis_id`, `address`, `lat`, `lon` and `detour_miles`. The response headers `X-External-API-Calls` and `X-Processing-Time-Ms` make the call budget and latency visible in Postman.

### Errors

The body is always `{"error": <code>, "detail": <message>}`.

| HTTP | `error` | When |
|---|---|---|
| 400 | `invalid_request` | missing or invalid parameters |
| 400 | `invalid_location` / `invalid_parameter` | unknown place, swapped coordinates, `start_fuel_pct` out of range |
| 400 | `outside_service_area` | not in the contiguous USA (e.g. `Toronto, ON`) |
| 422 | `no_feasible_plan` | a stretch longer than 500 mi has no station (includes `gap_start_mile` / `gap_end_mile`) |
| 502 | `routing_unavailable` | the routing provider timed out or failed (never a 500) |

Other endpoints: `GET /api/v1/route-plan/map/` (same parameters, Leaflet map), `GET /api/v1/health/`, `GET /api/docs/` (Swagger), `GET /api/schema/` (OpenAPI).

---

## How it works

```
request ──► resolve start/finish ──► 1 routing call ──► stations near route ──► optimizer ──► JSON / map
            (offline, 0 calls)        (OSRM, cached)     (KD-tree, in memory)    (exact DP)
```

### 1. The fuel CSV has no coordinates, so it's geocoded once, offline

The price file contains city/state and highway-exit addresses (`I-44, EXIT 283 & US-69`), but no latitude or longitude. Geocoding 6,700 stations per request, or even once through a free API, would break the "few API calls" requirement.

`python manage.py load_stations` instead matches each station's **city + state** against the public-domain **US Census Gazetteer** (places plus county subdivisions, about 100k names, stored in `data/us_places.csv`). Truck stops sit on the highway at that town, so the town's coordinates are accurate enough for planning.

| | |
|---|---|
| CSV rows | 8,151 |
| duplicate OPIS IDs merged (keeping the lowest price) | 905 |
| non-US rows skipped (Canadian provinces) | 620 |
| **stations loaded** | **6,422** |
| US match rate | **96.9%** (204 unmatched, mostly unincorporated hamlets) |

The same offline list resolves `City, ST` inputs, so the common request makes **exactly one** external call: the route. Free-text addresses fall back to one Nominatim (OpenStreetMap) lookup each, so a request never makes more than 3 calls. Lookups are cached for 24 h, as Nominatim's usage policy asks. Raw `lat,lon` input is checked against the Census US outline (`data/us_outline.json`), because the lower-48 bounding box also covers southern Canada and northern Mexico.

### 2. Stations along the route

All stations live in memory as numpy arrays, loaded once per worker and warmed up by gunicorn's `post_worker_init`. For each request:

1. A bounding-box prefilter cuts the candidates.
2. The route polyline is resampled every 0.5 mi into a `scipy` KD-tree.
3. Each candidate's nearest route point gives its **mile marker** and **detour distance**. Stations within 10 mi (`CORRIDOR_MILES`) are kept.

### 3. Optimizer (`planner/optimizer.py`)

The goal is to minimize **fuel cost + `stop_penalty_usd` × stops**.

A pure cheapest-fuel plan is mathematically optimal but impractical. On New York → Los Angeles it makes 15 stops, several of them for about 1 gallon at the next station 11 miles down the road to save a few cents. A small per-stop cost (default $5, standing for the driver's time) fixes that:

| New York → Los Angeles | stops | fuel cost |
|---|---|---|
| `stop_penalty_usd=0` (pure cheapest) | 15 | $698.55 |
| `stop_penalty_usd=5` (default) | **6** | **$705.60** (+1.0%) |

The algorithm is an exact dynamic program. It relies on a known property of optimal refueling (Khuller, Malekian & Mestre, *To Fill or Not to Fill*, 2007): some optimal plan buys, at every stop, either **a full tank** or **just enough to reach the next stop**. So on arrival the tank holds one of three things: empty, "full minus the distance since the last fill-up", or the starting fuel. That keeps the state space small, and a cross-country plan takes tens of milliseconds.

The tests check it against an exhaustive brute-force solver on 300 random instances, with and without a stop penalty. Mutation tests confirmed those tests catch real algorithm bugs.

### 4. Speed and call budget

| | external calls | server time |
|---|---|---|
| New route (e.g. Chicago → Dallas) | 1 | ~1.2 s (≈1.1 s is the OSRM call) |
| Same route again (cached 24 h) | **0** | ~25 ms (Chicago → Dallas), ~100–200 ms (New York → Los Angeles) |
| Start == finish | 0 | < 5 ms |

Measured with `python manage.py bench_route "New York, NY" "Los Angeles, CA" --runs 3`.

---

## Assumptions and limitations

- **The vehicle departs with a full tank** (`start_fuel_pct=100`). `total_fuel_cost_usd` is the money spent at stops during the trip, and the vehicle arrives with an empty tank. Pass `start_fuel_pct` to model a partly empty tank.
- **Station coordinates are town centroids**, not exact exits. `detour_miles` is the straight-line distance from the route to that point, and the fuel burned on detours isn't added.
- **Contiguous US only** (48 states + DC). Alaska and Hawaii aren't reachable by road from the lower 48 without leaving the country.
- **Prices are the static snapshot** in the provided CSV.
- **The public OSRM server is a shared demo service.** For production, set `ROUTING_PROVIDER=ors` with a free OpenRouteService key (`ORS_API_KEY`), or self-host OSRM (`OSRM_BASE_URL`).

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | (required when `DJANGO_DEBUG=0`) | |
| `DJANGO_DEBUG` | `0` | |
| `DJANGO_ALLOWED_HOSTS` / `DJANGO_CSRF_TRUSTED_ORIGINS` | | comma-separated |
| `ROUTING_PROVIDER` | `osrm` | `osrm` (free, no key) or `ors` |
| `ORS_API_KEY` | | only for `ors` |
| `STOP_PENALTY_USD` | `5` | default per-stop cost |
| `CORRIDOR_MILES` | `10` | maximum distance from the route to a station |
| `API_RATE_LIMIT` | `60/min` | per-client throttle, per worker (protects the free routing API) |
| `API_NUM_PROXIES` | `0` | trusted proxies in front of the app; `0` ignores the client-supplied `X-Forwarded-For` |

## Deployment

- **Render (free):** New → Blueprint → select this repo. `render.yaml` builds the Docker image with migrations and stations baked in. No database or API keys are needed.
- **CI:** `.github/workflows/ci.yml` runs ruff, the test suite and a Docker build on every push.

## Project layout

```
planner/
  geo/           normalize.py · places.py (offline City,ST lookup) · outline.py (point in US) · geometry.py · states.py
  stations_index.py   in-memory KD-tree corridor search
  optimizer.py        fill-or-just-enough DP with stop penalty
  services/      geocoding.py · routing.py (OSRM/ORS + cache) · trip.py (orchestration) · errors.py
  api/           serializers.py (response shape) · views.py · urls.py
  templates/planner/map.html   Leaflet map
  management/commands/  load_stations · bench_route
scripts/build_places.py   Census Gazetteer → data/us_places.csv
scripts/build_us_outline.py  Census nation outline → data/us_outline.json
tests/                    131 tests (unit, service, API, performance, brute-force cross-checks)
```

## Future work

- Exact station coordinates (geocode each exit once, offline) and the fuel cost of detours
- PostGIS instead of the in-memory index if the station list grows by orders of magnitude
- Redis as a shared cache across workers and instances
- Multi-waypoint trips and time-of-day pricing
