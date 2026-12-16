# PumpPath — Fuel-Optimal USA Route Planning API

A production-grade **Django 6.1** & **Django REST Framework** API that calculates the driving route between any two US locations and determines the **globally minimum-cost fuel stops** along the route using the OPIS truckstop dataset (`fuel-prices-for-be-assessment.csv`).

---

## Highlights & Engineering Decisions

- **Single External Routing Call:**
  - City/state inputs (e.g., `"Chicago, IL"`, `"Los Angeles, CA"`) are resolved in `< 0.1 ms` with **0 external API calls** using an embedded 17,916-city US Gazetteer ([`routing/data/us_cities_gazetteer.json`](routing/data/us_cities_gazetteer.json)).
  - Arbitrary street addresses fall back to Photon / Nominatim with strict USA boundary validation and caching.
  - Driving geometry and road distance are fetched in **1 single OSRM API call** (`overview=full&geometries=geojson`) and cached.
- **100% Station Dataset Coverage (6,738 Unique OPIS Truckstops):**
  - All `8,151` rows of `fuel-prices-for-be-assessment.csv` map to `6,738` unique `OPIS Truckstop ID`s (`678` IDs had multiple price/feed rows at the exact same address; deduplicated keeping the lowest `Retail Price` per `opis_id`).
  - Pre-geocoded (`100%` coverage) into [`routing/data/stations_geocoded.json`](routing/data/stations_geocoded.json) and indexed in an in-memory `0.25° × 0.25°` spatial grid for `< 5 ms` corridor matching.
- **Provably Optimal Fuel-Stop Solver:**
  - Models a **500-mile** maximum vehicle range and **10 MPG** fuel efficiency (configurable per request).
  - Solves the exact **Gas Station Problem** across all reachable initial stops and lookahead refuels:
    1. Buys just enough fuel to reach the nearest strictly cheaper station within 500 miles.
    2. If no reachable station is cheaper and the destination is within 500 miles, buys just enough to finish.
    3. Otherwise fills the tank to capacity at the current station and advances to the cheapest reachable station ahead.
- **Mapbox Interactive Maps & OpenAPI Docs:**
  - Returns RFC 7946 `route_map_geojson`, a standalone interactive Mapbox GL JS map (`/api/v1/route/map/`), a full-bleed planner UI (`/`), and Swagger UI (`/docs/`).

---

## Quickstart

```bash
# 1. Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Apply migrations & load all 6,738 fuel stations
python manage.py migrate
python manage.py load_fuel_stations

# 4. Run development server (or Gunicorn for production)
python manage.py runserver
# gunicorn pumppath.wsgi:application --bind 0.0.0.0:8000 --workers 4
```

Open **http://127.0.0.1:8000/** for the interactive Mapbox planner or **http://127.0.0.1:8000/docs/** for Swagger UI.

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` / `GET` | `/api/v1/route/` | Optimal route, fuel stops, total fuel cost, & GeoJSON map |
| `GET` | `/api/v1/route/map/` | Standalone interactive Mapbox GL JS route map |
| `GET` | `/api/v1/stations/` | Filterable OPIS fuel station directory (`state`, `city`, `max_price`) |
| `GET` | `/api/v1/health/` | Database, cache, and station dataset readiness check |
| `GET` | `/docs/` | Interactive Swagger UI |
| `GET` | `/api/v1/openapi.json` | OpenAPI 3.0.3 schema |

### Example Request (`POST /api/v1/route/`)

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/route/" \
  -H "Content-Type: application/json" \
  -d '{
    "start": "Chicago, IL",
    "finish": "Los Angeles, CA",
    "vehicle_range_miles": 500,
    "mpg": 10
  }'
```

### Example Response (abbreviated)

```json
{
  "route": {
    "distance_miles": 2018.63,
    "duration_formatted": "29h 13m",
    "external_api_calls": { "geocoding": 0, "routing": 1, "total": 1 }
  },
  "vehicle_profile": {
    "max_range_miles": 500.0,
    "mpg": 10.0,
    "tank_capacity_gallons": 50.0,
    "corridor_miles": 15.0
  },
  "fuel_summary": {
    "total_fuel_cost_usd": 461.69,
    "total_gallons_purchased": 151.86,
    "total_gallons_consumed": 201.863,
    "average_price_per_gallon": 3.0402,
    "savings_vs_worst_case_usd": 144.3,
    "fuel_stops_count": 12
  },
  "fuel_stops": [ ... ],
  "map_url": "http://127.0.0.1:8000/api/v1/route/map/?...",
  "route_map_geojson": { "type": "FeatureCollection", "features": [ ... ] }
}
```

A ready-to-import Postman collection is included at [`pumppath.postman_collection.json`](pumppath.postman_collection.json).

---

## Running Tests

```bash
pytest -v
```

Covers unit tests for the optimization solver, geospatial/USA-validation helpers, and integration tests across all API and web endpoints (`13/13` passing).
