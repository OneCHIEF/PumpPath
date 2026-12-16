"""OSRM routing client with single-call route fetching and response caching."""

import logging
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from routing.exceptions import NoRouteFoundError, RoutingServiceError
from routing.services.geo import METERS_PER_MILE, haversine_miles

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RouteResult:
    distance_miles: float
    duration_seconds: float
    coordinates: list[tuple[float, float]]  # (lat, lon) pairs
    cumulative_miles: list[float]          # cumulative miles at each vertex
    cache_hit: bool = False


def fetch_route(
    start_lat: float,
    start_lon: float,
    finish_lat: float,
    finish_lon: float,
) -> RouteResult:
    """
    Fetch a driving route between two coordinates using a single OSRM API call.
    Caches identical coordinate pairs in Django cache.
    """
    cache_key = (
        f'pumppath:osrm:{start_lat:.5f},{start_lon:.5f}:'
        f'{finish_lat:.5f},{finish_lon:.5f}'
    )
    cached = cache.get(cache_key)
    if cached is not None:
        return RouteResult(
            distance_miles=cached.distance_miles,
            duration_seconds=cached.duration_seconds,
            coordinates=cached.coordinates,
            cumulative_miles=cached.cumulative_miles,
            cache_hit=True,
        )

    base_url = settings.PUMPPATH['OSRM_BASE_URL'].rstrip('/')
    url = (
        f'{base_url}/route/v1/driving/'
        f'{start_lon:.6f},{start_lat:.6f};{finish_lon:.6f},{finish_lat:.6f}'
    )
    params = {
        'overview': 'full',
        'geometries': 'geojson',
        'steps': 'false',
    }
    timeout = settings.PUMPPATH['EXTERNAL_TIMEOUT_SECONDS']
    headers = {'User-Agent': 'PumpPath/1.0'}

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
    except requests.RequestException as exc:
        logger.error('OSRM request failed: %s', exc)
        raise RoutingServiceError(
            'Unable to reach the routing service.',
            details={'upstream_error': str(exc)},
        ) from exc
    except ValueError as exc:
        raise RoutingServiceError('Invalid JSON received from routing service.') from exc

    if payload.get('code') != 'Ok' or not payload.get('routes'):
        raise NoRouteFoundError(
            f"No drivable route found between start and finish ({payload.get('code', 'Unknown')})."
        )

    route = payload['routes'][0]
    raw_coords = route['geometry']['coordinates']  # [lon, lat]
    if len(raw_coords) < 2:
        raise NoRouteFoundError('Routing service returned a degenerate route.')

    coords: list[tuple[float, float]] = [(float(lat), float(lon)) for lon, lat in raw_coords]
    cum_miles: list[float] = [0.0]
    total_geo_miles = 0.0
    for i in range(1, len(coords)):
        seg_mi = haversine_miles(
            coords[i - 1][0],
            coords[i - 1][1],
            coords[i][0],
            coords[i][1],
        )
        total_geo_miles += seg_mi
        cum_miles.append(total_geo_miles)

    osrm_distance_miles = float(route['distance']) / METERS_PER_MILE
    # Scale cumulative polyline distances to match OSRM's authoritative road distance
    if total_geo_miles > 0:
        scale = osrm_distance_miles / total_geo_miles
        cum_miles = [d * scale for d in cum_miles]

    result = RouteResult(
        distance_miles=osrm_distance_miles,
        duration_seconds=float(route['duration']),
        coordinates=coords,
        cumulative_miles=cum_miles,
        cache_hit=False,
    )
    cache.set(cache_key, result, timeout=settings.PUMPPATH['ROUTE_CACHE_TTL_SECONDS'])
    return result
