"""End-to-end route and fuel-stop planning orchestrator."""

from dataclasses import asdict
from typing import Any
from urllib.parse import urlencode

from routing.services.corridor import find_corridor_stations
from routing.services.geocoder import GeocodedLocation, geocode_location
from routing.services.optimizer import OptimizationResult, optimize_fuel_stops
from routing.services.osrm import RouteResult, fetch_route


def _format_duration(seconds: float) -> str:
    total_minutes = max(0, round(seconds / 60.0))
    hours, mins = divmod(total_minutes, 60)
    if hours > 0:
        return f'{hours}h {mins}m'
    return f'{mins}m'


def _downsample_coords(coords: list[tuple[float, float]], max_points: int = 1200) -> list[list[float]]:
    """Convert (lat, lon) tuples to GeoJSON [lon, lat] pairs, preserving endpoints."""
    n = len(coords)
    if n <= max_points:
        return [[round(lon, 5), round(lat, 5)] for lat, lon in coords]
    step = (n - 1) / (max_points - 1)
    indices = sorted({round(i * step) for i in range(max_points - 1)} | {0, n - 1})
    return [[round(coords[i][1], 5), round(coords[i][0], 5)] for i in indices]


def _build_geojson(
    start: GeocodedLocation,
    finish: GeocodedLocation,
    route: RouteResult,
    opt: OptimizationResult,
    include_full_geometry: bool,
) -> dict[str, Any]:
    features: list[dict[str, Any]] = []

    if include_full_geometry:
        features.append(
            {
                'type': 'Feature',
                'properties': {
                    'feature_type': 'route',
                    'distance_miles': round(route.distance_miles, 2),
                    'duration_minutes': round(route.duration_seconds / 60.0, 1),
                },
                'geometry': {
                    'type': 'LineString',
                    'coordinates': _downsample_coords(route.coordinates),
                },
            }
        )

    features.append(
        {
            'type': 'Feature',
            'properties': {
                'feature_type': 'start',
                'name': start.display_name,
                'query': start.query,
            },
            'geometry': {
                'type': 'Point',
                'coordinates': [round(start.longitude, 5), round(start.latitude, 5)],
            },
        }
    )

    for stop in opt.fuel_stops:
        features.append(
            {
                'type': 'Feature',
                'properties': {
                    'feature_type': 'fuel_stop',
                    'stop_number': stop.stop_number,
                    'opis_id': stop.opis_id,
                    'station_name': stop.station_name,
                    'address': stop.address,
                    'city': stop.city,
                    'state': stop.state,
                    'retail_price_per_gallon': stop.retail_price_per_gallon,
                    'gallons_purchased': stop.gallons_purchased,
                    'cost_usd': stop.cost_usd,
                    'distance_from_start_miles': stop.distance_from_start_miles,
                    'detour_miles': stop.detour_miles,
                },
                'geometry': {
                    'type': 'Point',
                    'coordinates': [round(stop.longitude, 5), round(stop.latitude, 5)],
                },
            }
        )

    features.append(
        {
            'type': 'Feature',
            'properties': {
                'feature_type': 'finish',
                'name': finish.display_name,
                'query': finish.query,
            },
            'geometry': {
                'type': 'Point',
                'coordinates': [round(finish.longitude, 5), round(finish.latitude, 5)],
            },
        }
    )

    return {
        'type': 'FeatureCollection',
        'features': features,
    }


def plan_fuel_optimal_route(
    start_input: str | dict[str, Any],
    finish_input: str | dict[str, Any],
    vehicle_range_miles: float = 500.0,
    mpg: float = 10.0,
    corridor_miles: float = 15.0,
    include_full_geometry: bool = True,
    map_base_url: str = '/api/v1/route/map/',
) -> dict[str, Any]:
    """Execute full route + fuel optimization pipeline and return structured API payload."""
    start_loc = geocode_location(start_input)
    finish_loc = geocode_location(finish_input)

    route = fetch_route(
        start_loc.latitude,
        start_loc.longitude,
        finish_loc.latitude,
        finish_loc.longitude,
    )

    corridor_stations = find_corridor_stations(
        route.coordinates,
        route.cumulative_miles,
        corridor_miles=corridor_miles,
    )

    opt = optimize_fuel_stops(
        total_distance_miles=route.distance_miles,
        stations_along_route=corridor_stations,
        max_range_miles=vehicle_range_miles,
        mpg=mpg,
    )

    external_geo_calls = sum(
        1 for loc in (start_loc, finish_loc) if loc.source in ('photon', 'nominatim')
    )
    external_route_calls = 0 if route.cache_hit else 1

    map_params = urlencode({
        'start': f'{start_loc.latitude:.5f},{start_loc.longitude:.5f}',
        'finish': f'{finish_loc.latitude:.5f},{finish_loc.longitude:.5f}',
        'vehicle_range_miles': vehicle_range_miles,
        'mpg': mpg,
        'corridor_miles': corridor_miles,
    })

    return {
        'route': {
            'start': asdict(start_loc),
            'finish': asdict(finish_loc),
            'distance_miles': round(route.distance_miles, 2),
            'duration_minutes': round(route.duration_seconds / 60.0, 1),
            'duration_formatted': _format_duration(route.duration_seconds),
            'external_api_calls': {
                'geocoding': external_geo_calls,
                'routing': external_route_calls,
                'total': external_geo_calls + external_route_calls,
            },
        },
        'vehicle_profile': {
            'max_range_miles': vehicle_range_miles,
            'mpg': mpg,
            'tank_capacity_gallons': round(vehicle_range_miles / mpg, 2),
            'corridor_miles': corridor_miles,
        },
        'fuel_summary': {
            'total_fuel_cost_usd': opt.total_fuel_cost_usd,
            'total_gallons_purchased': opt.total_gallons_purchased,
            'total_gallons_consumed': opt.total_gallons_consumed,
            'average_price_per_gallon': opt.average_price_per_gallon,
            'estimated_full_trip_fuel_cost_usd': opt.estimated_full_trip_fuel_cost_usd,
            'savings_vs_worst_case_usd': opt.savings_vs_worst_case_usd,
            'fuel_stops_count': len(opt.fuel_stops),
            'candidate_stations_considered': opt.candidate_stations_considered,
        },
        'fuel_stops': [asdict(s) for s in opt.fuel_stops],
        'map_url': f'{map_base_url}?{map_params}',
        'route_map_geojson': _build_geojson(
            start_loc, finish_loc, route, opt, include_full_geometry
        ),
    }
