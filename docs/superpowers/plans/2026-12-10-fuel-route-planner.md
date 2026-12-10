# Fuel Route Planner API — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A deployed Django API that, given a start and finish in the USA, returns the driving route, the cheapest fuel stops for a 500-mile-range / 10-MPG vehicle, the total fuel cost, and a viewable map — using exactly one external routing call per request.

**Architecture:** Fuel stations are geocoded **offline, once** (CSV city+state → US Census Gazetteer centroid) and stored in the DB; at runtime they live in an in-memory numpy/KD-tree index. A request resolves start/finish offline when possible, makes **one** OpenRouteService directions call (cached), snaps stations within a corridor to mile markers along the route, and runs the greedy "gas-station problem" optimizer. A Leaflet HTML endpoint renders the same result as a map.

**Tech Stack:** Python 3.14, Django 6.1.4, Django REST Framework 3.18.3, drf-spectacular (OpenAPI), numpy + scipy (cKDTree), requests, gunicorn + whitenoise, pytest + pytest-django + responses, ruff, Docker, Render (free web service), GitHub Actions.

**Spec:** `docs/assignment.md`

## Global Constraints

- Django version: latest stable = `Django==6.1.4` (pinned). DRF `djangorestframework==3.18.3`. If any pinned package refuses Django 6.1 at install time, stop and report — do not downgrade Django.
- Vehicle: `MAX_RANGE_MILES = 500`, `MPG = 10` → tank = 50 gallons. Both live in `settings.FUEL_PLANNER` and are never hard-coded elsewhere.
- External API budget: **≤ 3 external calls per request** (1 route + up to 2 geocodes); the common "City, ST" path makes **exactly 1**. Every response reports the count in `meta.external_api_calls`.
- Routing provider: OpenRouteService `POST https://api.openrouteservice.org/v2/directions/driving-car/geojson`, header `Authorization: <ORS_API_KEY>`, body `{"coordinates": [[lon,lat],[lon,lat]]}`; `features[0].properties.summary.distance` is **meters**; geometry coords are **[lon, lat]**. Free-tier max route length 6,000 km. Fallback provider: OSRM public `https://router.project-osrm.org/route/v1/driving/{lon},{lat};{lon},{lat}?overview=full&geometries=geojson`.
- Locations accepted: lower-48 USA + DC only (bbox lat 24.4–49.5, lon −125.0 – −66.9). Anything else → HTTP 400.
- No secrets in git: `ORS_API_KEY`, `DJANGO_SECRET_KEY` come from env; `.env` is git-ignored; `.env.example` is committed.
- Money output rounded to 2 decimals, gallons to 2, miles to 1. Internal math in float.
- All station geocoding happens at data-load time. **No request ever geocodes a station.**
- Latency target: < 300 ms server time excluding the routing call; < 50 ms on a cache hit.

## Review Focus

1. **Gap longer than 500 mi with no station in the corridor** (sparse West, or unmatched cities) — expect HTTP 422 naming the gap's start/end mile, never a 500 or an infinite loop. → Task 6 `test_raises_when_gap_exceeds_range`, Task 10 `test_infeasible_returns_422`.
2. **Trip shorter than the starting fuel range / start == finish** — expect 200, zero stops, `total_fuel_cost_usd: 0.0`. → Task 6 `test_no_stops_when_within_range`, Task 9 `test_same_start_and_finish`.
3. **Non-US or malformed input** ("Toronto, ON", "51.5,-0.12", lat/lon swapped "-74.0,40.7", gibberish text) — expect 400 with a message telling the user the accepted formats (`City, ST` or `lat,lon`). → Task 7 tests.
4. **Routing provider failure** (timeout, 429 quota, 5xx, malformed JSON) — expect 502 with `{"error": "routing_unavailable"}` within ~10 s, never a stack trace. → Task 8 tests, Task 10 `test_routing_error_returns_502`.
5. **Duplicate / multi-station cities** (same OPIS ID twice, many stations sharing one city centroid) — expect one station per OPIS ID at its lowest price and deterministic stop choice. → Task 3 `test_duplicate_ids_keep_lowest_price`, Task 5 `test_same_point_stations_keep_cheapest`.

---

## File Structure

```
(repo root = C:\Users\karan\Desktop\assesment, GitHub name: fuel-route-planner)
├── manage.py
├── config/                              Django project
│   ├── settings.py                      env-driven settings, FUEL_PLANNER block, prod security
│   ├── urls.py                          /api/v1/…, /api/docs/, /api/schema/
│   └── wsgi.py
├── planner/                             the single Django app
│   ├── apps.py
│   ├── models.py                        FuelStation
│   ├── stations_loader.py               parse_station_rows()
│   ├── geo/
│   │   ├── normalize.py                 normalize_place_name()
│   │   ├── places.py                    PlaceLookup (offline City,ST → lat/lon)
│   │   └── geometry.py                  haversine, cumulative miles, densify, unit-xyz
│   ├── stations_index.py                StationIndex (in-memory, corridor search)
│   ├── optimizer.py                     plan_fuel_stops() greedy algorithm
│   ├── services/
│   │   ├── errors.py                    PlannerError hierarchy
│   │   ├── geocoding.py                 resolve_location()
│   │   ├── routing.py                   get_route() — ORS / OSRM + cache
│   │   └── trip.py                      plan_trip() orchestrator
│   ├── api/
│   │   ├── serializers.py               request serializer + build_trip_payload()
│   │   ├── views.py                     RoutePlanView, RoutePlanMapView, HealthView
│   │   └── urls.py
│   ├── templates/planner/map.html       Leaflet map
│   └── management/commands/{load_stations,bench_route}.py
├── scripts/build_places.py              Census Gazetteer → data/us_places.csv (run once)
├── data/
│   ├── fuel-prices-for-be-assessment.csv
│   └── us_places.csv                    committed, generated
├── tests/                               pytest suite (mirrors planner/), conftest.py
│   └── fixtures/                        small CSVs + ors_route.json + osrm_route.json
├── postman/FuelRoutePlanner.postman_collection.json
├── Dockerfile, .dockerignore, render.yaml, gunicorn.conf.py
├── requirements.txt, requirements-dev.txt, pyproject.toml (ruff + pytest config)
├── .env.example, .gitignore
├── .github/workflows/ci.yml
└── README.md
```

---

# PHASE 0 — Foundation (Day 1, ~1 h)

### Task 1: Project scaffold, settings, health endpoint

**Files:**
- Create: `manage.py`, `config/{__init__,settings,urls,wsgi}.py`, `planner/{__init__,apps}.py`, `planner/api/{__init__,urls,views}.py`, `requirements.txt`, `requirements-dev.txt`, `pyproject.toml`, `.gitignore`, `.env.example`, `tests/conftest.py`
- Move: `fuel-prices-for-be-assessment.csv` → `data/`
- Test: `tests/test_health.py`

**Interfaces:**
- Produces: `settings.FUEL_PLANNER = {"MAX_RANGE_MILES": 500, "MPG": 10, "CORRIDOR_MILES": 10, "DEFAULT_START_FUEL_PCT": 100, "ROUTING_PROVIDER": env("ROUTING_PROVIDER", "ors"), "ORS_API_KEY": env("ORS_API_KEY", ""), "HTTP_TIMEOUT_S": 10, "ROUTE_CACHE_TTL_S": 86400}`; URL name `health` at `/api/v1/health/`.

- [ ] **Step 1:** `git init`, create venv (`python -m venv .venv`), write `requirements.txt`:
  `Django==6.1.4, djangorestframework==3.18.3, drf-spectacular, numpy, scipy, requests, gunicorn, whitenoise, python-dotenv` (then pin each to the version pip resolved, via `pip freeze`).
  `requirements-dev.txt`: `-r requirements.txt`, `pytest, pytest-django, responses, ruff`.
- [ ] **Step 2:** `pip install -r requirements-dev.txt` → Expected: installs cleanly with Django 6.1.4. If DRF/drf-spectacular reject Django 6.1, stop and report.
- [ ] **Step 3:** `django-admin startproject config .` then `python manage.py startapp planner`. Settings read env via `os.environ` + `python-dotenv` (`load_dotenv()` at top):
  - `DJANGO_SECRET_KEY` (required unless `DJANGO_DEBUG=1`), `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` (comma list), `DJANGO_CSRF_TRUSTED_ORIGINS` (comma list).
  - Apps: `rest_framework`, `drf_spectacular`, `planner`. Whitenoise middleware right after SecurityMiddleware; `STATIC_ROOT = BASE_DIR / "staticfiles"`.
  - `CACHES` = LocMemCache. DRF: `DEFAULT_THROTTLE_CLASSES=["rest_framework.throttling.AnonRateThrottle"]`, `DEFAULT_THROTTLE_RATES={"anon": "60/min"}`, `DEFAULT_SCHEMA_CLASS="drf_spectacular.openapi.AutoSchema"`.
  - When `not DEBUG`: `SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO","https")`, `SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)`, `SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True`, `SECURE_HSTS_SECONDS = 3600`.
  - Logging: console handler; `planner` logger at INFO.
  - `pyproject.toml`: `[tool.pytest.ini_options] DJANGO_SETTINGS_MODULE="config.settings"`, `testpaths=["tests"]`; `[tool.ruff] line-length=110`. `tests/conftest.py` sets `DJANGO_DEBUG=1` and provides `fixtures_dir`, `api_client`.
- [ ] **Step 4: Write the failing test**

```python
def test_health_ok(client):
    r = client.get("/api/v1/health/")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
```

- [ ] **Step 5:** `pytest tests/test_health.py -v` → FAIL (404).
- [ ] **Step 6:** Implement `HealthView(APIView)` returning `{"status": "ok", "stations_loaded": 0}` (real count from Task 3); wire `config/urls.py` → `path("api/v1/", include("planner.api.urls"))`, plus `api/schema/` (`SpectacularAPIView`) and `api/docs/` (`SpectacularSwaggerView`).
- [ ] **Step 7:** `pytest -v` → PASS; `ruff check .` → clean; `python manage.py check` → no issues.
- [ ] **Step 8:** `.gitignore` covers `.venv/ .env db.sqlite3 __pycache__/ staticfiles/ *.stackdump`. Commit: `chore: scaffold Django 6.1 project with health endpoint`.

---

# PHASE 1 — Data foundation (Day 1, ~3 h)

### Task 2: Offline place lookup (City, ST → lat/lon)

**Files:**
- Create: `planner/geo/{__init__,normalize,places}.py`, `scripts/build_places.py`, `data/us_places.csv`
- Test: `tests/geo/test_normalize.py`, `tests/geo/test_places.py`, `tests/fixtures/places_small.csv`

**Interfaces:**
- Produces: `normalize_place_name(name: str, strip_lsad: bool = False) -> str`; `class PlaceLookup` with `from_csv(path: Path) -> PlaceLookup`, `lookup(city: str, state: str) -> tuple[float, float] | None`; `get_place_lookup() -> PlaceLookup` (`functools.cache`, reads `settings.BASE_DIR / "data/us_places.csv"`).
- `us_places.csv` columns: `state,name_key,lat,lon` (state = 2-letter USPS, name_key already normalized).

Source data: US Census 2024 Gazetteer **places** file (public domain) `https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_place_national.zip` (tab-separated; use columns `USPS`, `NAME`, `INTPTLAT`, `INTPTLONG`). If the CSV match rate (Task 3) is < 95 %, also ingest `2024_Gaz_cousubs_national.zip` (county subdivisions — same columns) into the same output, places taking precedence.

Normalization rules (exact, applied in order):
1. Uppercase, strip.
2. If `strip_lsad=True` (Gazetteer input only): remove a trailing Census LSAD suffix `CITY AND BOROUGH | CITY | TOWN | VILLAGE | CDP | BOROUGH | MUNICIPALITY | TOWNSHIP` — only when at least one word remains.
3. `.` and `'` → removed; `-` → space.
4. Whole-word token map: `ST`→`SAINT`, `STE`→`SAINTE`, `FT`→`FORT`, `MT`→`MOUNT`, `PT`→`POINT`.
5. Collapse whitespace.

- [ ] **Step 1: Write failing tests**

```python
@pytest.mark.parametrize(
    "raw,strip,expected",
    [
        ("St. Louis city", True, "SAINT LOUIS"),
        ("Big Cabin town", True, "BIG CABIN"),
        ("Ft. Worth", False, "FORT WORTH"),
        ("Mt Vernon", False, "MOUNT VERNON"),
        ("Winston-Salem city", True, "WINSTON SALEM"),
        ("  tomah  ", False, "TOMAH"),
    ],
)
def test_normalize(raw, strip, expected):
    assert normalize_place_name(raw, strip_lsad=strip) == expected


def test_lookup_hits_and_misses(fixtures_dir):
    pl = PlaceLookup.from_csv(fixtures_dir / "places_small.csv")
    lat, lon = pl.lookup("Big Cabin", "OK")
    assert lat == pytest.approx(36.54, abs=0.05) and lon == pytest.approx(-95.22, abs=0.05)
    assert pl.lookup("Big Cabin", "TX") is None  # state matters
    assert pl.lookup("Nowhere", "OK") is None
    assert pl.lookup("big cabin", "ok") is not None  # case-insensitive
```

(`places_small.csv` fixture: hand-written rows incl. `OK,BIG CABIN,36.5398,-95.2208`, `WI,TOMAH,43.9786,-90.5040`, `AZ,GILA BEND,32.9478,-112.7168`.)

- [ ] **Step 2:** `pytest tests/geo -v` → FAIL (ImportError).
- [ ] **Step 3:** Implement `normalize_place_name` and `PlaceLookup` (dict keyed by `(STATE, name_key)`; on duplicate key keep the first row).
- [ ] **Step 4:** `pytest tests/geo -v` → PASS.
- [ ] **Step 5:** Implement `scripts/build_places.py`: `python scripts/build_places.py <places.txt> [<cousubs.txt>] --out data/us_places.csv`. Reads TSV with `encoding="latin-1"`, strips whitespace from header names (the Gazetteer's last header has trailing spaces). Download/unzip the Gazetteer into a scratch dir outside the repo; commit only `data/us_places.csv`.
- [ ] **Step 6:** Sanity check: `python -c "from planner.geo.places import PlaceLookup as P; p=P.from_csv('data/us_places.csv'); print(p.lookup('Tomah','WI'), p.lookup('Gila Bend','AZ'))"` → two tuples near (43.98, −90.50) and (32.95, −112.72).
- [ ] **Step 7:** Commit: `feat: offline US place lookup from Census Gazetteer`.

### Task 3: FuelStation model + `load_stations` command

**Files:**
- Create: `planner/models.py`, `planner/migrations/0001_initial.py` (generated), `planner/stations_loader.py`, `planner/management/commands/load_stations.py`
- Modify: `planner/api/views.py` (HealthView reports `FuelStation.objects.count()`)
- Test: `tests/test_stations_loader.py`, `tests/fixtures/stations_small.csv`

**Interfaces:**
- Consumes: `PlaceLookup.lookup`, `get_place_lookup()` (Task 2).
- Produces:
  - `FuelStation(models.Model)`: `opis_id = IntegerField(unique=True)`, `name = CharField(max_length=255)`, `address = CharField(max_length=255)`, `city = CharField(max_length=100)`, `state = CharField(max_length=2, db_index=True)`, `rack_id = IntegerField()`, `retail_price = DecimalField(max_digits=10, decimal_places=6)`, `lat = FloatField()`, `lon = FloatField()`. `Meta.ordering = ["opis_id"]`.
  - `@dataclass LoadResult: stations: list[FuelStation]; rows_read: int; duplicates_merged: int; unmatched: list[tuple[str, str]]` (unsaved instances).
  - `parse_station_rows(rows: Iterable[dict[str, str]], lookup: PlaceLookup) -> LoadResult`
  - Command `python manage.py load_stations [--csv data/fuel-prices-for-be-assessment.csv]` — idempotent: inside `transaction.atomic()` delete all, then `bulk_create(batch_size=1000)`. Prints `Loaded {n} stations from {rows} rows ({dup} duplicates merged, {u} unmatched cities, match rate {pct:.1f}%)`; writes the first 20 unmatched `(city, state)` pairs to stderr.

Rules: duplicates by `OPIS Truckstop ID` → keep the row with the lowest price (tie → first seen). Rows whose city/state don't resolve are skipped and counted. Strip whitespace from every field; price parsed with `Decimal(...)`.

- [ ] **Step 1: Write failing tests** (`station_rows` fixture = `csv.DictReader` over `stations_small.csv`: id 20 twice @3.899 and @3.799 in Gila Bend AZ, id 7 in Big Cabin OK, id 9 in Atlantis WI; `place_lookup` = fixture `PlaceLookup`)

```python
def test_duplicate_ids_keep_lowest_price(place_lookup, station_rows):
    res = parse_station_rows(station_rows, place_lookup)
    by_id = {s.opis_id: s for s in res.stations}
    assert by_id[20].retail_price == Decimal("3.799")
    assert res.duplicates_merged == 1 and res.rows_read == 4


def test_unmatched_cities_are_skipped_and_reported(place_lookup, station_rows):
    res = parse_station_rows(station_rows, place_lookup)
    assert 9 not in {s.opis_id for s in res.stations}
    assert ("Atlantis", "WI") in res.unmatched


def test_stations_get_coordinates(place_lookup, station_rows):
    s = next(s for s in parse_station_rows(station_rows, place_lookup).stations if s.opis_id == 7)
    assert s.lat == pytest.approx(36.54, abs=0.05)


@pytest.mark.django_db
def test_command_is_idempotent(fixtures_dir, monkeypatch, place_lookup):
    monkeypatch.setattr("planner.management.commands.load_stations.get_place_lookup", lambda: place_lookup)
    call_command("load_stations", csv=str(fixtures_dir / "stations_small.csv"))
    call_command("load_stations", csv=str(fixtures_dir / "stations_small.csv"))
    assert FuelStation.objects.count() == 2
```

- [ ] **Step 2:** `pytest tests/test_stations_loader.py -v` → FAIL.
- [ ] **Step 3:** Implement model, `python manage.py makemigrations planner`, loader, command.
- [ ] **Step 4:** `pytest -v` → PASS.
- [ ] **Step 5:** Run on the real file: `python manage.py migrate && python manage.py load_stations` → record the printed numbers. **Acceptance: match rate ≥ 95 %.** If lower: read the unmatched list, add cousubs ingestion (Task 2 Step 5) and/or extra normalization tokens (with a test per token), re-run.
- [ ] **Step 6:** Commit: `feat: FuelStation model and offline-geocoded load_stations command`.

---

# PHASE 2 — Core engine, no network (Day 1 evening → Day 2 morning, ~4 h)

### Task 4: Geometry utilities

**Files:**
- Create: `planner/geo/geometry.py`
- Test: `tests/geo/test_geometry.py`

**Interfaces:**
- Produces (numpy-vectorized, `EARTH_RADIUS_MILES = 3958.8`):
  - `haversine_miles(lat1, lon1, lat2, lon2) -> float | np.ndarray`
  - `cumulative_miles(latlon: np.ndarray) -> np.ndarray` — input `(N,2)` [lat, lon]; output `(N,)`, starts at 0.
  - `densify(latlon: np.ndarray, cum: np.ndarray, step_miles: float = 0.5) -> tuple[np.ndarray, np.ndarray]` — linear interpolation so no consecutive gap exceeds `step_miles`.
  - `to_unit_xyz(lat: np.ndarray, lon: np.ndarray) -> np.ndarray` — `(..., 3)` on the unit sphere.
  - `miles_to_chord(miles: float) -> float` — `2 * sin(miles / (2 * R))`, for KD-tree radius queries.

- [ ] **Step 1: Write failing tests**

```python
def test_haversine_nyc_la():
    assert haversine_miles(40.7128, -74.0060, 34.0522, -118.2437) == pytest.approx(2445, abs=5)


def test_cumulative_is_monotonic_and_sums():
    pts = np.array([[35.0, -100.0], [35.0, -99.0], [35.0, -98.0]])
    cum = cumulative_miles(pts)
    assert cum[0] == 0 and np.all(np.diff(cum) > 0)
    assert cum[-1] == pytest.approx(2 * haversine_miles(35, -100, 35, -99), rel=1e-9)


def test_densify_caps_spacing():
    pts = np.array([[35.0, -100.0], [35.0, -90.0]])
    d_pts, d_cum = densify(pts, cumulative_miles(pts), step_miles=0.5)
    assert np.max(np.diff(d_cum)) <= 0.5 + 1e-9
    assert d_cum[-1] == pytest.approx(cumulative_miles(pts)[-1])
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit: `feat: vectorized geometry helpers`.

### Task 5: In-memory station index + corridor search

**Files:**
- Create: `planner/stations_index.py`
- Test: `tests/test_stations_index.py`

**Interfaces:**
- Consumes: Task 4 helpers; `FuelStation` (Task 3).
- Produces:
  - `@dataclass(frozen=True, slots=True) RouteStation: opis_id: int; name: str; address: str; city: str; state: str; lat: float; lon: float; price: float; mile: float; offset_miles: float`
  - `class StationIndex`: `__init__(self, records: Sequence[dict])` (keys = FuelStation field names, `retail_price` as float; precomputes lat/lon/price arrays and station xyz once); `classmethod from_db() -> StationIndex`; `__len__`; `stations_along_route(route_latlon: np.ndarray, route_cum: np.ndarray, corridor_miles: float) -> list[RouteStation]` sorted by `mile` ascending.
  - `get_station_index() -> StationIndex` — process-wide lazy singleton (`functools.cache` over `from_db()`); `reset_station_index() -> None` clears it.

Algorithm for `stations_along_route` (pinned for speed):
1. Bounding-box prefilter of stations against the route bbox padded by `corridor_miles / 69` degrees (lon pad divided by `cos(mean_lat)`).
2. `densify(route, step_miles=0.5)`, build `scipy.spatial.cKDTree(to_unit_xyz(route))` (route tree, small — built per request).
3. `tree.query(station_xyz, distance_upper_bound=miles_to_chord(corridor_miles))` → nearest route vertex per station; drop `inf` distances.
4. `mile = route_cum[idx]`, `offset_miles = haversine(station, route[idx])`.
5. Collapse stations at identical `(lat, lon)` to the single cheapest (tie → lowest `opis_id`).

- [ ] **Step 1: Write failing tests**

```python
ROUTE = np.array([[35.0, -100.0], [35.0, -90.0]])  # straight east-west line, ~566 mi


def make_index(*rows):
    return StationIndex(
        [
            dict(opis_id=i, name=f"S{i}", address="", city="", state="OK", retail_price=p, lat=lat, lon=lon)
            for i, (lat, lon, p) in enumerate(rows, 1)
        ]
    )


def test_station_near_route_is_included_with_mile_marker():
    [s] = make_index((35.05, -95.0, 3.0)).stations_along_route(ROUTE, cumulative_miles(ROUTE), 10)
    assert s.mile == pytest.approx(haversine_miles(35, -100, 35, -95), abs=1.0)
    assert s.offset_miles == pytest.approx(3.45, abs=0.2)


def test_station_far_from_route_is_excluded():
    assert make_index((36.0, -95.0, 3.0)).stations_along_route(ROUTE, cumulative_miles(ROUTE), 10) == []


def test_results_sorted_by_mile():
    idx = make_index((35.0, -92.0, 3.0), (35.0, -98.0, 3.5))
    miles = [s.mile for s in idx.stations_along_route(ROUTE, cumulative_miles(ROUTE), 10)]
    assert miles == sorted(miles)


def test_same_point_stations_keep_cheapest():
    [s] = make_index((35.0, -95.0, 3.9), (35.0, -95.0, 3.1)).stations_along_route(
        ROUTE, cumulative_miles(ROUTE), 10
    )
    assert s.price == 3.1
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit: `feat: in-memory KD-tree station corridor index`.

### Task 6: Fuel-stop optimizer (the heart of the assessment)

**Files:**
- Create: `planner/optimizer.py`
- Test: `tests/test_optimizer.py`

**Interfaces:**
- Consumes: `RouteStation` (Task 5).
- Produces:
  - `@dataclass(frozen=True) FuelStop: station: RouteStation; gallons: float; cost: float; fuel_on_arrival_gallons: float`
  - `@dataclass(frozen=True) FuelPlan: stops: list[FuelStop]; total_gallons_purchased: float; total_cost: float; total_gallons_used: float`
  - `class NoFeasiblePlan(Exception): __init__(self, gap_start_mile: float, gap_end_mile: float)` — stores both as attributes; message `"No fuel station within {range} miles between mile {a:.0f} and mile {b:.0f}"`.
  - `plan_fuel_stops(stations: Sequence[RouteStation], total_miles: float, *, max_range_miles: float, mpg: float, start_fuel_miles: float) -> FuelPlan`

Algorithm (classic greedy for a fixed route — optimal for linear pricing). Work in **miles of range**; convert only when buying (`gallons = miles / mpg`, `cost = gallons * price`). The origin is a virtual station at mile 0 with price `+inf` (nothing can be bought there):

```
pos = ORIGIN(mile=0, price=inf); fuel = start_fuel_miles
loop:
    reach  = fuel if pos is ORIGIN else max_range_miles
    ahead  = [s for s in stations if pos.mile < s.mile <= min(pos.mile + reach, total_miles)]
    cheaper = first s in ahead (by mile) with s.price < pos.price
    if cheaper is None and total_miles - pos.mile <= reach:
        buy max(0, (total_miles - pos.mile) - fuel); stop                  # finish
    elif cheaper:
        buy max(0, (cheaper.mile - pos.mile) - fuel); drive to cheaper     # just enough
    elif ahead:
        buy max_range_miles - fuel; drive to min(ahead, key=(price, mile)) # fill up
    else:
        raise NoFeasiblePlan(pos.mile, next station mile beyond pos, else total_miles)
    on drive: fuel -= (next.mile - pos.mile)
```

Record a `FuelStop` only when gallons bought > 1e-9. `total_gallons_used = total_miles / mpg`.

- [ ] **Step 1: Write failing tests** (helper `st(mile, price)` builds a `RouteStation` with zeros elsewhere and a unique `opis_id`; `K = dict(max_range_miles=500, mpg=10)`)

```python
def test_no_stops_when_within_range():
    plan = plan_fuel_stops([st(100, 3.0)], 300, start_fuel_miles=500, **K)
    assert plan.stops == [] and plan.total_cost == 0


def test_buys_only_enough_to_reach_cheaper_station():
    plan = plan_fuel_stops([st(100, 4.0), st(300, 3.0)], 700, start_fuel_miles=150, **K)
    assert [(s.station.mile, round(s.gallons, 2)) for s in plan.stops] == [(100, 15.0), (300, 40.0)]
    assert plan.total_cost == pytest.approx(15 * 4.0 + 40 * 3.0)  # 180.0


def test_fills_up_when_current_is_cheapest_in_range():
    plan = plan_fuel_stops([st(100, 3.0), st(550, 4.0)], 1000, start_fuel_miles=100, **K)
    assert [round(s.gallons, 2) for s in plan.stops] == [50.0, 40.0]
    assert plan.total_cost == pytest.approx(50 * 3.0 + 40 * 4.0)  # 310.0


def test_when_filling_moves_to_cheapest_reachable_not_nearest():
    plan = plan_fuel_stops([st(0.5, 3.0), st(200, 4.0), st(400, 3.5)], 900, start_fuel_miles=10, **K)
    assert [s.station.mile for s in plan.stops] == [0.5, 400]


def test_raises_when_gap_exceeds_range():
    with pytest.raises(NoFeasiblePlan) as e:
        plan_fuel_stops([st(100, 3.0), st(700, 3.0)], 900, start_fuel_miles=500, **K)
    assert (e.value.gap_start_mile, e.value.gap_end_mile) == (100, 700)


def test_raises_when_first_station_unreachable():
    with pytest.raises(NoFeasiblePlan):
        plan_fuel_stops([st(80, 3.0)], 600, start_fuel_miles=50, **K)


def test_never_exceeds_tank_and_never_runs_dry():
    rng = random.Random(7)
    stations = sorted(
        (st(rng.uniform(0, 2800), rng.uniform(2.7, 6.4)) for _ in range(400)), key=lambda s: s.mile
    )
    plan = plan_fuel_stops(stations, 2800, start_fuel_miles=500, **K)
    for s in plan.stops:
        assert s.fuel_on_arrival_gallons >= -1e-6 and s.fuel_on_arrival_gallons + s.gallons <= 50 + 1e-6
    assert plan.total_gallons_purchased == pytest.approx((2800 - 500) / 10, abs=1e-6)
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement exactly the pseudocode. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit: `feat: greedy optimal fuel-stop planner`.

---

# PHASE 3 — External integrations (Day 2, ~3 h)

### Task 7: Location resolution (offline first, ORS geocode fallback)

**Files:**
- Create: `planner/services/{__init__,errors,geocoding}.py`
- Test: `tests/services/test_geocoding.py`

**Interfaces:**
- Consumes: `get_place_lookup()` (Task 2).
- Produces:
  - `errors.py`: `class PlannerError(Exception)`; subclasses `InvalidLocation`, `OutsideServiceArea`, `RoutingUnavailable` (Task 9 adds `InvalidParameter`).
  - `@dataclass(frozen=True) Location: label: str; lat: float; lon: float; source: Literal["coords", "places", "geocoder"]`
  - `resolve_location(text: str) -> Location`
  - `in_lower48(lat: float, lon: float) -> bool`; constant `LOWER48_STATES: frozenset[str]` (48 states + DC).

Resolution order:
1. `^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$` → (lat, lon), `source="coords"`. If outside lower-48 but the swapped pair is inside → `InvalidLocation("Coordinates look swapped; use 'lat,lon'")`.
2. `^(.+),\s*([A-Za-z]{2})$`: if the code is in `LOWER48_STATES` → `PlaceLookup` (`source="places"`, label `"City, ST"`); if found → done; if not found → fall through to step 3. If the code is not a lower-48 code → `OutsideServiceArea`.
3. ORS geocode `GET https://api.openrouteservice.org/geocode/search` params `api_key, text, boundary.country=US, size=1` (1 external call, `source="geocoder"`, label = `properties.label`). No features → `InvalidLocation("Could not find '…'. Use 'City, ST' (e.g. 'Dallas, TX') or 'lat,lon'.")`. Network errors → `RoutingUnavailable`.
4. Every result must pass `in_lower48`, else `OutsideServiceArea`.

- [ ] **Step 1: Write failing tests** (`place_lookup_fixture` monkeypatches `get_place_lookup` with the Task 2 fixture; HTTP mocked with `responses`)

```python
def test_coordinates_input():
    loc = resolve_location("40.7128, -74.0060")
    assert (loc.source, loc.lat, loc.lon) == ("coords", 40.7128, -74.006)


def test_swapped_coordinates_rejected():
    with pytest.raises(InvalidLocation, match="swapped"):
        resolve_location("-74.0060,40.7128")


def test_city_state_offline_makes_no_http_call(place_lookup_fixture):
    with responses.RequestsMock():  # any real request would error
        loc = resolve_location("Big Cabin, OK")
    assert loc.source == "places"


def test_non_us_state_code_rejected():
    with pytest.raises(OutsideServiceArea):
        resolve_location("Toronto, ON")


def test_coordinates_outside_usa_rejected():
    with pytest.raises(OutsideServiceArea):
        resolve_location("51.5,-0.12")


@responses.activate
def test_free_text_uses_geocoder_once():
    responses.get(
        re.compile(r"https://api\.openrouteservice\.org/geocode/search.*"),
        json={
            "features": [
                {
                    "geometry": {"coordinates": [-77.0365, 38.8977]},
                    "properties": {"label": "White House, Washington, DC, USA"},
                }
            ]
        },
    )
    loc = resolve_location("1600 Pennsylvania Ave NW Washington")
    assert loc.source == "geocoder" and len(responses.calls) == 1


@responses.activate
def test_unknown_free_text_is_invalid():
    responses.get(re.compile(r".*/geocode/search.*"), json={"features": []})
    with pytest.raises(InvalidLocation, match="City, ST"):
        resolve_location("qwxzy nowhere")
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit: `feat: offline-first location resolution`.

### Task 8: Routing client (ORS primary, OSRM optional, cached)

**Files:**
- Create: `planner/services/routing.py`
- Test: `tests/services/test_routing.py`, `tests/fixtures/ors_route.json`, `tests/fixtures/osrm_route.json`

**Interfaces:**
- Consumes: `Location`, `RoutingUnavailable` (Task 7); `settings.FUEL_PLANNER`.
- Produces:
  - `@dataclass(frozen=True) Route: latlon: np.ndarray; distance_miles: float; duration_s: float; provider: str`
  - `get_route(start: Location, end: Location) -> tuple[Route, bool]` — `(route, from_cache)`.
  - Cache key `f"route:v1:{provider}:{start.lat:.4f},{start.lon:.4f}:{end.lat:.4f},{end.lon:.4f}"`, TTL `ROUTE_CACHE_TTL_S`; stored value has `latlon` as a plain list.

Rules: exactly one HTTP request with `timeout=HTTP_TIMEOUT_S`. Convert `[lon,lat]` → `[lat,lon]`. Meters → miles (`/ 1609.344`). Any `requests.RequestException`, non-2xx, missing `features`/`routes`, or an ORS `error` body → `RoutingUnavailable(<short reason>)`; log status + `body[:300]`. Provider chosen by `ROUTING_PROVIDER` (`"ors"` | `"osrm"`); OSRM needs no key; provider `ors` with empty key → `RoutingUnavailable("ORS_API_KEY not configured")`. **No automatic failover** (preserves the 1-call guarantee).

- [ ] **Step 1: Write failing tests** (`NYC`, `PHL` = `Location` constants; autouse fixture `cache.clear()`)

```python
@responses.activate
def test_ors_route_parsed(ors_fixture):
    responses.post("https://api.openrouteservice.org/v2/directions/driving-car/geojson", json=ors_fixture)
    route, cached = get_route(NYC, PHL)
    assert not cached and route.provider == "ors"
    assert route.latlon[0].tolist() == pytest.approx([40.7128, -74.006], abs=1e-2)  # lat first
    meters = ors_fixture["features"][0]["properties"]["summary"]["distance"]
    assert route.distance_miles == pytest.approx(meters / 1609.344)


@responses.activate
def test_second_identical_request_hits_cache(ors_fixture):
    responses.post(re.compile(r".*/directions/.*"), json=ors_fixture)
    get_route(NYC, PHL)
    _, cached = get_route(NYC, PHL)
    assert cached and len(responses.calls) == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(status=429, json={"error": "quota"}),
        dict(status=503, body="down"),
        dict(body=requests.ConnectTimeout()),
        dict(status=200, json={"oops": 1}),
    ],
)
@responses.activate
def test_provider_failures_raise_routing_unavailable(kwargs):
    responses.post(re.compile(r".*/directions/.*"), **kwargs)
    with pytest.raises(RoutingUnavailable):
        get_route(NYC, PHL)


@responses.activate
def test_osrm_provider(settings, osrm_fixture):
    settings.FUEL_PLANNER = {**settings.FUEL_PLANNER, "ROUTING_PROVIDER": "osrm"}
    responses.get(re.compile(r"https://router\.project-osrm\.org/route/v1/driving/.*"), json=osrm_fixture)
    route, _ = get_route(NYC, PHL)
    assert route.provider == "osrm" and route.distance_miles > 0
```

(Generate `ors_route.json` once by calling ORS manually for NYC→Philadelphia and trimming the coordinate list to ~50 points; same for OSRM.)

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Manual smoke with a real key in `.env`: `python manage.py shell -c "from planner.services.geocoding import resolve_location as r; from planner.services.routing import get_route; print(get_route(r('Chicago, IL'), r('Dallas, TX'))[0].distance_miles)"` → roughly 920–980.
- [ ] **Step 6:** Commit: `feat: cached ORS/OSRM routing client`.

---

# PHASE 4 — API layer (Day 2 afternoon, ~3 h)

### Task 9: Trip orchestrator

**Files:**
- Create: `planner/services/trip.py`
- Modify: `planner/services/errors.py` (add `InvalidParameter(PlannerError)`)
- Test: `tests/services/test_trip.py`

**Interfaces:**
- Consumes: `resolve_location`, `get_route`, `get_station_index().stations_along_route`, `plan_fuel_stops`, `NoFeasiblePlan`, `cumulative_miles`.
- Produces:
  - `@dataclass(frozen=True) TripResult: start: Location; finish: Location; route: Route; plan: FuelPlan; start_fuel_pct: float; corridor_station_count: int; external_api_calls: int; route_cached: bool; timings_ms: dict[str, float]`
  - `plan_trip(start_text: str, finish_text: str, *, start_fuel_pct: float | None = None) -> TripResult`

Rules: `start_fuel_pct` default `DEFAULT_START_FUEL_PCT` (100 = vehicle departs with a full tank — documented assumption); must satisfy `0 < pct <= 100` else `InvalidParameter` (validated **before** any lookup). `start_fuel_miles = pct / 100 * MAX_RANGE_MILES`. `external_api_calls` = number of locations with `source == "geocoder"` + (0 if route cached else 1). If start and finish are < 0.1 mi apart → skip routing: 2-point zero-length `Route(provider="none")`, empty `FuelPlan`, 0 routing calls. `timings_ms` keys: `geocode, route, corridor, optimize, total` (`time.perf_counter`). `NoFeasiblePlan` propagates.

- [ ] **Step 1: Write failing tests** (`fake_route` monkeypatches `planner.services.trip.get_route` → straight 1,200-mile synthetic `Route`, `from_cache=False`; `fake_route_cached` same with `True`; `fake_index` patches `get_station_index` with a `make_index` of stations every 150 miles)

```python
def test_plan_trip_city_inputs_one_api_call(fake_route, fake_index, place_lookup_fixture):
    res = plan_trip("Big Cabin, OK", "Tomah, WI")
    assert res.external_api_calls == 1 and len(res.plan.stops) >= 2
    assert set(res.timings_ms) == {"geocode", "route", "corridor", "optimize", "total"}


def test_cached_route_reports_zero_calls(fake_route_cached, fake_index, place_lookup_fixture):
    assert plan_trip("Big Cabin, OK", "Tomah, WI").external_api_calls == 0


def test_same_start_and_finish(fake_index, place_lookup_fixture):
    res = plan_trip("Big Cabin, OK", "Big Cabin, OK")
    assert res.plan.stops == [] and res.plan.total_cost == 0 and res.external_api_calls == 0


@pytest.mark.parametrize("pct", [0, -5, 101])
def test_bad_start_fuel_rejected(pct):
    with pytest.raises(InvalidParameter):
        plan_trip("Big Cabin, OK", "Tomah, WI", start_fuel_pct=pct)
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit: `feat: trip planning orchestrator`.

### Task 10: REST endpoint, serializers, error mapping, OpenAPI

**Files:**
- Create: `planner/api/serializers.py`
- Modify: `planner/api/views.py`, `planner/api/urls.py`
- Test: `tests/api/test_route_plan.py`

**Interfaces:**
- Consumes: `plan_trip`, `TripResult`, `PlannerError` subclasses, `NoFeasiblePlan`.
- Produces: URL name `route-plan` → `/api/v1/route-plan/`, **GET** (`?start=&finish=&start_fuel_pct=`) and **POST** (JSON body, same fields). `RoutePlanRequestSerializer(start=CharField(max_length=200), finish=CharField(max_length=200), start_fuel_pct=FloatField(required=False))`. `build_trip_payload(result: TripResult, *, start_query: str, finish_query: str, map_url: str, max_geometry_points: int = 1500) -> dict` (reused by Task 11).

Response (exact keys):

```json
{
  "start":  {"query": "Chicago, IL", "label": "Chicago, IL", "lat": 41.88, "lon": -87.63},
  "finish": {"query": "…", "label": "…", "lat": 0, "lon": 0},
  "summary": {
    "total_distance_miles": 0.0, "estimated_duration_hours": 0.0,
    "vehicle": {"max_range_miles": 500, "mpg": 10, "tank_gallons": 50, "start_fuel_pct": 100},
    "total_gallons_used": 0.0, "total_gallons_purchased": 0.0,
    "total_fuel_cost_usd": 0.0, "number_of_stops": 0
  },
  "fuel_stops": [{"order": 1, "opis_id": 0, "name": "", "address": "", "city": "", "state": "",
                  "lat": 0, "lon": 0, "price_per_gallon": 0.0, "mile_marker": 0.0,
                  "detour_miles": 0.0, "gallons_purchased": 0.0, "cost_usd": 0.0}],
  "route": {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[-87.63, 41.88]]},
            "properties": {"provider": "ors", "points_returned": 0, "points_original": 0}},
  "map_url": "https://<host>/api/v1/route-plan/map/?start=…&finish=…",
  "meta": {"external_api_calls": 1, "route_cached": false, "corridor_stations_considered": 0,
           "timings_ms": {"geocode": 0, "route": 0, "corridor": 0, "optimize": 0, "total": 0}}
}
```

`total_fuel_cost_usd` = money spent at stops on this trip. Geometry output: GeoJSON `[lon, lat]`, stride-downsampled to ≤ `max_geometry_points`, always keeping first and last points. Response headers: `X-Processing-Time-Ms`, `X-External-API-Calls`. `map_url` built with `request.build_absolute_uri(reverse("route-plan-map"))` + urlencoded query.

Error mapping (body always `{"error": <code>, "detail": <message>}`):

| Exception | HTTP | `error` |
|---|---|---|
| serializer invalid | 400 | `invalid_request` (detail = serializer errors) |
| `InvalidLocation` / `InvalidParameter` | 400 | `invalid_location` / `invalid_parameter` |
| `OutsideServiceArea` | 400 | `outside_service_area` |
| `NoFeasiblePlan` | 422 | `no_feasible_plan` (+ `gap_start_mile`, `gap_end_mile`) |
| `RoutingUnavailable` | 502 | `routing_unavailable` |

Annotate with `@extend_schema` (request serializer, query params, an example response) so `/api/docs/` is useful.

- [ ] **Step 1: Write failing tests** (`fake_trip_result` monkeypatches `planner.api.views.plan_trip` to return a small `TripResult` with 2 stops)

```python
def test_get_success_shape(api_client, fake_trip_result):
    r = api_client.get("/api/v1/route-plan/", {"start": "Chicago, IL", "finish": "Dallas, TX"})
    body = r.json()
    assert r.status_code == 200
    assert set(body) == {"start", "finish", "summary", "fuel_stops", "route", "map_url", "meta"}
    assert body["summary"]["total_fuel_cost_usd"] == round(fake_trip_result.plan.total_cost, 2)
    assert r["X-External-API-Calls"] == "1"


def test_post_json_equivalent_to_get(api_client, fake_trip_result):
    r = api_client.post(
        "/api/v1/route-plan/", {"start": "Chicago, IL", "finish": "Dallas, TX"}, format="json"
    )
    assert r.status_code == 200


def test_missing_finish_is_400(api_client):
    r = api_client.get("/api/v1/route-plan/", {"start": "Chicago, IL"})
    assert r.status_code == 400 and r.json()["error"] == "invalid_request"


def test_outside_area_returns_400(api_client, monkeypatch):
    monkeypatch.setattr("planner.api.views.plan_trip", Mock(side_effect=OutsideServiceArea("x")))
    r = api_client.get("/api/v1/route-plan/", {"start": "Toronto, ON", "finish": "Dallas, TX"})
    assert r.status_code == 400 and r.json()["error"] == "outside_service_area"


def test_infeasible_returns_422(api_client, monkeypatch):
    monkeypatch.setattr("planner.api.views.plan_trip", Mock(side_effect=NoFeasiblePlan(100.0, 700.0)))
    body = api_client.get("/api/v1/route-plan/", {"start": "a", "finish": "b"}).json()
    assert body["error"] == "no_feasible_plan" and body["gap_end_mile"] == 700.0


def test_routing_error_returns_502(api_client, monkeypatch):
    monkeypatch.setattr("planner.api.views.plan_trip", Mock(side_effect=RoutingUnavailable("x")))
    r = api_client.get("/api/v1/route-plan/", {"start": "a", "finish": "b"})
    assert r.status_code == 502 and r.json()["error"] == "routing_unavailable"


def test_geometry_is_downsampled_and_lon_lat(trip_result_5000_points):
    payload = build_trip_payload(trip_result_5000_points, start_query="a", finish_query="b", map_url="u")
    coords = payload["route"]["geometry"]["coordinates"]
    assert len(coords) <= 1500 and coords[0][0] < 0  # lon first (negative in USA)
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS; open `http://127.0.0.1:8000/api/docs/` and confirm the endpoint + example render.
- [ ] **Step 5:** Commit: `feat: route-plan REST endpoint with error mapping and OpenAPI docs`.

### Task 11: Map view (Leaflet)

**Files:**
- Create: `planner/templates/planner/map.html`
- Modify: `planner/api/views.py` (`RoutePlanMapView`), `planner/api/urls.py` (name `route-plan-map` → `/api/v1/route-plan/map/`)
- Test: `tests/api/test_map_view.py`

**Interfaces:**
- Consumes: `plan_trip`, `build_trip_payload` (Task 10).
- Produces: HTML page; same query params as GET route-plan; errors render a small HTML message with the same status codes as Task 10.

Template: Leaflet 1.9 from unpkg with SRI `integrity` hashes, OSM tiles with attribution. Payload injected via `{{ payload|json_script:"trip-data" }}` (XSS-safe — never `|safe`). Draws the route polyline, green start / red finish markers, numbered fuel-stop markers with popups (name, city/state, $/gal, gallons, cost, mile marker), `fitBounds` to the route, and a fixed summary panel (distance, stops, total cost, API calls, server ms).

- [ ] **Step 1: Write failing tests**

```python
def test_map_renders(client, fake_trip_result):
    r = client.get("/api/v1/route-plan/map/", {"start": "Chicago, IL", "finish": "Dallas, TX"})
    html = r.content.decode()
    assert r.status_code == 200 and "leaflet" in html.lower() and 'id="trip-data"' in html


def test_map_escapes_station_names(
    client, trip_result_with_script_name
):  # a stop named "<script>alert(1)</script>"
    html = client.get("/api/v1/route-plan/map/", {"start": "a", "finish": "b"}).content.decode()
    assert "<script>alert(1)</script>" not in html
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS; open the map in a browser for Chicago → Los Angeles and visually confirm the markers sit on the route.
- [ ] **Step 5:** Commit: `feat: Leaflet route map view`.

---

# PHASE 5 — Performance & hardening (Day 2 evening, ~1.5 h)

### Task 12: Performance guard, warm-up, request logging

**Files:**
- Create: `tests/test_performance.py`, `planner/management/commands/bench_route.py`
- Modify: `planner/api/views.py` (log line), `planner/management/commands/load_stations.py` (call `reset_station_index()` at end)

**Interfaces:**
- Consumes: everything above.
- Produces: `python manage.py bench_route "<start>" "<finish>" --runs 5` printing per-stage `timings_ms` per run (run 1 uncached, rest cached). One INFO log per request: `route_plan start=… finish=… miles=… stops=… cost=… calls=… cached=… total_ms=…`.

Warm-up is done by gunicorn's `post_worker_init` hook (Task 13), **not** in `AppConfig.ready()` (no DB access at import time).

- [ ] **Step 1: Write the test**

```python
def test_engine_fast_on_cross_country_route(synthetic_8k_index, synthetic_3000mi_route):
    t = time.perf_counter()
    route = synthetic_3000mi_route
    stations = synthetic_8k_index.stations_along_route(route.latlon, cumulative_miles(route.latlon), 10)
    plan_fuel_stops(stations, route.distance_miles, max_range_miles=500, mpg=10, start_fuel_miles=500)
    assert (time.perf_counter() - t) < 0.3
```

(`synthetic_8k_index`: 8,000 stations uniform-random in the lower-48 bbox, seed 42; `synthetic_3000mi_route`: 6,000 points from (40.71, −74.00) to (34.05, −118.24) with a small sinusoidal wiggle.)

- [ ] **Step 2:** Run. If it passes, keep it as a regression guard. If not, profile (`python -m cProfile -s cumtime manage.py bench_route …`) and fix the hotspot (usual culprits: Python loops over stations, recomputing station xyz per request, `ahead` scans in the optimizer — use `bisect` on the sorted miles).
- [ ] **Step 3:** Implement `bench_route` and the request log line. Run `python manage.py bench_route "New York, NY" "Los Angeles, CA" --runs 3` with a real key → record cold and cached `total_ms` for the README.
- [ ] **Step 4:** `pytest -q` → all PASS; `ruff check .` clean.
- [ ] **Step 5:** Commit: `perf: performance guard, bench command, request logging`.

---

# PHASE 6 — Deployment (Day 3 morning, ~2.5 h)

### Task 13: Production container

**Files:**
- Create: `Dockerfile`, `.dockerignore`, `gunicorn.conf.py`

**Interfaces:**
- Produces: an image serving on `$PORT` (default 8000) with migrations applied and stations loaded **at build time** into `/app/db.sqlite3`. The station data is static reference data, so baking it into the image means zero runtime setup and no external DB.

`Dockerfile`:

```dockerfile
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN export DJANGO_SECRET_KEY=build-only DJANGO_DEBUG=0 \
 && python manage.py collectstatic --noinput \
 && python manage.py migrate --noinput \
 && python manage.py load_stations
RUN useradd --create-home app && chown -R app /app
USER app
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "-c", "gunicorn.conf.py"]
```

`gunicorn.conf.py`: `bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"`, `workers = int(os.environ.get("WEB_CONCURRENCY", 2))`, `timeout = 30`, `accesslog = "-"`, and

```python
def post_worker_init(worker):
    from planner.geo.places import get_place_lookup
    from planner.stations_index import get_station_index

    get_place_lookup()
    get_station_index()
```

`.dockerignore`: `.venv .git .env __pycache__ *.stackdump db.sqlite3 docs tests postman .github`.

- [ ] **Step 1:** `DJANGO_DEBUG=0 DJANGO_SECRET_KEY=<50 random chars> DJANGO_ALLOWED_HOSTS=localhost python manage.py check --deploy` → no errors (HSTS preload/subdomains warnings acceptable; note them in README).
- [ ] **Step 2:** `docker build -t fuel-route-planner .` → success.
- [ ] **Step 3:** `docker run --rm -p 8000:8000 -e DJANGO_SECRET_KEY=… -e DJANGO_ALLOWED_HOSTS=localhost -e SECURE_SSL_REDIRECT=0 -e ORS_API_KEY=… fuel-route-planner` → `curl localhost:8000/api/v1/health/` shows `stations_loaded` equal to the Task 3 count; `curl "localhost:8000/api/v1/route-plan/?start=Chicago,%20IL&finish=Dallas,%20TX"` → 200.
- [ ] **Step 4:** Commit: `build: production Dockerfile and gunicorn config`.

### Task 14: Deploy to Render + CI

**Files:**
- Create: `render.yaml`, `.github/workflows/ci.yml`

**Interfaces:**
- Produces: public HTTPS URL `https://fuel-route-planner.onrender.com` (or Render-assigned variant) and a green CI badge.

`render.yaml`:

```yaml
services:
  - type: web
    name: fuel-route-planner
    runtime: docker
    plan: free
    healthCheckPath: /api/v1/health/
    envVars:
      - key: DJANGO_SECRET_KEY
        generateValue: true
      - key: DJANGO_DEBUG
        value: "0"
      - key: DJANGO_ALLOWED_HOSTS
        value: ".onrender.com"
      - key: DJANGO_CSRF_TRUSTED_ORIGINS
        value: "https://*.onrender.com"
      - key: ROUTING_PROVIDER
        value: ors
      - key: ORS_API_KEY
        sync: false
```

`ci.yml`: on push + PR → `actions/checkout` → `actions/setup-python` (3.14, pip cache) → `pip install -r requirements-dev.txt` → `ruff check .` → `pytest -q` (env `DJANGO_DEBUG=1`; no ORS key needed — all HTTP mocked) → `docker build .`.

- [ ] **Step 1:** Create a **public** GitHub repo `fuel-route-planner`, push `main`. CI must go green.
- [ ] **Step 2:** Render → New → Blueprint → select the repo → enter the `ORS_API_KEY` secret → deploy.
- [ ] **Step 3:** Verify live: health 200; Chicago→Dallas 200 with stops; New York→Los Angeles 200; `start=Toronto, ON` → 400; map URL renders over HTTPS.
- [ ] **Step 4:** Render free instances sleep after ~15 min idle (cold start ~30–60 s): hit `/api/v1/health/` a minute before recording the Loom.
- [ ] **Step 5:** Add CI badge + live URL to README. Commit: `ci: GitHub Actions and Render blueprint`.

---

# PHASE 7 — Delivery (Day 3 afternoon, ~2 h)

### Task 15: README + Postman collection

**Files:**
- Create: `README.md`, `postman/FuelRoutePlanner.postman_collection.json`

README sections, in order: summary + live URL + CI badge · Quick start (venv and Docker, ≤ 6 commands each) · API reference (params, trimmed response, error table from Task 10, link to `/api/docs/`) · **Design decisions** (1 routing call; offline station geocoding with the Task 3 match-rate numbers; 10-mile corridor; greedy algorithm + why it's optimal; full-tank start assumption & `start_fuel_pct`; caching) · Performance (Task 12 numbers) · Assumptions & limitations (city-centroid station coordinates, detour miles not added to fuel burned, lower-48 only, static price snapshot) · Testing · Future work (PostGIS, precise station geocoding, Redis cache, multi-waypoint, per-station detour cost).

Postman collection: variable `{{base_url}}` (default = live Render URL). Requests: Health · Chicago→Dallas (GET) · New York→Los Angeles (POST JSON) · Dallas→Houston (short trip, 0 stops) · Low start fuel (`start_fuel_pct=20`) · Coordinates input (`40.7128,-74.0060` → `34.0522,-118.2437`) · Error: outside USA (`Toronto, ON`) · Error: missing `finish` · Map URL. Each request has a test script asserting its expected status code.

- [ ] **Step 1:** Write both; run the collection (Postman Runner or `npx newman run postman/…`) against the live URL → all assertions pass.
- [ ] **Step 2:** Re-read README on a clean clone: every command copy-pastes and works.
- [ ] **Step 3:** Commit: `docs: README and Postman collection`.

### Task 16: Final verification, Loom, submission

- [ ] **Step 1:** Fresh clone into a scratch dir → follow README Quick start verbatim → tests pass, server runs.
- [ ] **Step 2:** Secrets audit: `git log -p | grep -iE "ORS_API_KEY=.{10}|SECRET_KEY=.{20}"` → no hits (except `build-only`).
- [ ] **Step 3:** Record the Loom (≤ 5:00):
  - 0:00–0:25 — Problem + headline: "one routing call per request, ~X ms server time."
  - 0:25–2:20 — Postman on the live URL: New York→Los Angeles (stops, cost, `meta.external_api_calls: 1`, timings) → same request again (cached: 0 calls, ms) → Dallas→Houston (0 stops) → Toronto (clean 400) → open `map_url` in the browser.
  - 2:20–4:20 — Code tour: `load_stations` (offline geocoding — *why*), `stations_index.py` (KD-tree corridor), `optimizer.py` (greedy rule in one sentence), `trip.py` (orchestration + call counting), tests + green CI.
  - 4:20–5:00 — Assumptions + what you'd do next.
- [ ] **Step 4:** Submit in Teamtailor: GitHub URL + Loom URL (+ live URL as a bonus) before the 3-day deadline.

---

## Schedule

| Day | Phases | Exit criterion |
|---|---|---|
| Day 1 | 0, 1, start 2 | `load_stations` match rate ≥ 95 %; geometry + index tests green |
| Day 2 | finish 2, 3, 4, 5 | New York→Los Angeles works locally end-to-end with 1 API call; perf test green |
| Day 3 | 6, 7 | Live on Render, CI green, Loom recorded, submitted |
