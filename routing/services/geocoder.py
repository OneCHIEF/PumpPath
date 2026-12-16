"""Fast USA-validated geocoding service with local gazetteer + Photon/Nominatim fallback."""

import json
import logging
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from django.conf import settings
from django.core.cache import cache

from routing.exceptions import LocationNotFoundError, LocationOutsideUSAError
from routing.services.geo import US_STATE_ABBRS, US_STATE_NAME_TO_ABBR, is_within_usa

logger = logging.getLogger(__name__)

GAZETTEER_PATH = Path(__file__).resolve().parents[1] / 'data' / 'us_cities_gazetteer.json'
_GAZETTEER_LOCK = threading.Lock()
_GAZETTEER_CACHE: dict[str, tuple[float, float]] | None = None

COORD_PATTERN = re.compile(r'^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$')


@dataclass(frozen=True)
class GeocodedLocation:
    query: str
    display_name: str
    latitude: float
    longitude: float
    source: str


def _get_gazetteer() -> dict[str, tuple[float, float]]:
    global _GAZETTEER_CACHE
    if _GAZETTEER_CACHE is not None:
        return _GAZETTEER_CACHE
    with _GAZETTEER_LOCK:
        if _GAZETTEER_CACHE is None:
            with GAZETTEER_PATH.open('r', encoding='utf-8') as f:
                raw = json.load(f)
            _GAZETTEER_CACHE = {k: (float(v[0]), float(v[1])) for k, v in raw.items()}
    return _GAZETTEER_CACHE


def _normalize_city_state(text: str) -> tuple[str, str] | None:
    """Parse inputs like 'Chicago, IL', 'Chicago, Illinois', or 'New York, NY, USA'."""
    cleaned = re.sub(r',?\s*\b(usa|united states(?: of america)?|us)\b\.?\s*$', '', text.strip(), flags=re.IGNORECASE)
    parts = [p.strip() for p in cleaned.split(',') if p.strip()]
    if len(parts) != 2:
        return None
    city = ' '.join(parts[0].split()).lower()
    state_raw = parts[1].strip()
    state_upper = state_raw.upper()
    if state_upper in US_STATE_ABBRS:
        return city, state_upper
    state_abbr = US_STATE_NAME_TO_ABBR.get(state_raw.lower())
    if state_abbr:
        return city, state_abbr
    return None


def _lookup_gazetteer(text: str) -> GeocodedLocation | None:
    parsed = _normalize_city_state(text)
    if not parsed:
        return None
    city, state = parsed
    gaz = _get_gazetteer()
    candidates = [city]
    if city.startswith('st '):
        candidates.append('saint ' + city[3:])
    elif city.startswith('st. '):
        candidates.append('saint ' + city[4:])
    elif city.startswith('saint '):
        candidates.append('st. ' + city[6:])

    for cand in candidates:
        key = f'{cand}|{state}'
        if key in gaz:
            lat, lon = gaz[key]
            return GeocodedLocation(
                query=text,
                display_name=f'{cand.title()}, {state}, USA',
                latitude=lat,
                longitude=lon,
                source='local_gazetteer',
            )
    return None


def _geocode_via_photon(query: str, timeout: float) -> GeocodedLocation | None:
    base_url = settings.PUMPPATH['PHOTON_BASE_URL'].rstrip('/')
    headers = {'User-Agent': 'PumpPath/1.0'}
    # Bias toward geographic center of CONUS
    params = {'q': f'{query}, USA', 'limit': 3, 'lat': 39.8283, 'lon': -98.5795}
    resp = requests.get(f'{base_url}/api/', params=params, headers=headers, timeout=timeout)
    resp.raise_for_status()
    features = resp.json().get('features', [])
    for feat in features:
        props = feat.get('properties', {})
        country_code = props.get('countrycode')
        lon, lat = feat['geometry']['coordinates']
        if is_within_usa(float(lat), float(lon), country_code=country_code):
            name_parts = [
                props.get('name'),
                props.get('city'),
                props.get('state'),
                props.get('country'),
            ]
            display = ', '.join(dict.fromkeys(p for p in name_parts if p)) or query
            return GeocodedLocation(
                query=query,
                display_name=display,
                latitude=float(lat),
                longitude=float(lon),
                source='photon',
            )
    if features:
        lon, lat = features[0]['geometry']['coordinates']
        cc = features[0].get('properties', {}).get('countrycode')
        if not is_within_usa(float(lat), float(lon), country_code=cc):
            raise LocationOutsideUSAError(
                f"Location '{query}' resolved outside the United States."
            )
    return None


def _geocode_via_nominatim(query: str, timeout: float) -> GeocodedLocation | None:
    base_url = settings.PUMPPATH['NOMINATIM_BASE_URL'].rstrip('/')
    headers = {'User-Agent': 'PumpPath/1.0'}
    params = {'q': query, 'format': 'json', 'limit': 1, 'countrycodes': 'us'}
    resp = requests.get(f'{base_url}/search', params=params, headers=headers, timeout=timeout)
    resp.raise_for_status()
    results = resp.json()
    if results:
        lat = float(results[0]['lat'])
        lon = float(results[0]['lon'])
        if not is_within_usa(lat, lon):
            raise LocationOutsideUSAError(
                f"Location '{query}' resolved outside the United States."
            )
        return GeocodedLocation(
            query=query,
            display_name=results[0].get('display_name', query),
            latitude=lat,
            longitude=lon,
            source='nominatim',
        )
    return None


def geocode_location(value: str | dict[str, Any]) -> GeocodedLocation:
    """
    Resolve a location string or {lat, lon} dict to a USA-validated GeocodedLocation.
    Checks:
      1. Explicit coordinates
      2. Local US cities gazetteer (0 external API calls)
      3. Django cache
      4. Photon + Nominatim fallback
    """
    if isinstance(value, dict):
        try:
            lat = float(value['lat'])
            lon = float(value['lon'])
        except (KeyError, TypeError, ValueError) as exc:
            raise LocationNotFoundError('Coordinate object must contain numeric "lat" and "lon".') from exc
        if not is_within_usa(lat, lon):
            raise LocationOutsideUSAError(f'Coordinates ({lat}, {lon}) are outside the United States.')
        return GeocodedLocation(
            query=f'{lat},{lon}',
            display_name=f'{lat:.5f}, {lon:.5f}',
            latitude=lat,
            longitude=lon,
            source='coordinates',
        )

    query = ' '.join(str(value).strip().split())
    if not query:
        raise LocationNotFoundError('Location cannot be empty.')

    coord_match = COORD_PATTERN.match(query)
    if coord_match:
        lat = float(coord_match.group(1))
        lon = float(coord_match.group(2))
        if not is_within_usa(lat, lon):
            raise LocationOutsideUSAError(f'Coordinates ({lat}, {lon}) are outside the United States.')
        return GeocodedLocation(
            query=query,
            display_name=f'{lat:.5f}, {lon:.5f}',
            latitude=lat,
            longitude=lon,
            source='coordinates',
        )

    local_hit = _lookup_gazetteer(query)
    if local_hit is not None:
        return local_hit

    cache_key = f'pumppath:geo:{query.lower()}'
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    timeout = settings.PUMPPATH['EXTERNAL_TIMEOUT_SECONDS']
    last_error: Exception | None = None
    for provider in (_geocode_via_photon, _geocode_via_nominatim):
        try:
            loc = provider(query, timeout)
            if loc is not None:
                cache.set(cache_key, loc, timeout=settings.PUMPPATH['GEOCODE_CACHE_TTL_SECONDS'])
                return loc
        except LocationOutsideUSAError:
            raise
        except Exception as exc:
            logger.warning('Geocoder provider %s failed for %r: %s', provider.__name__, query, exc)
            last_error = exc

    if last_error is not None:
        raise LocationNotFoundError(
            f"Could not geocode location '{query}'.",
            details={'upstream_error': str(last_error)},
        )
    raise LocationNotFoundError(f"Could not find US location matching '{query}'.")
