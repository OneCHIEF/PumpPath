"""Geospatial utilities for PumpPath."""

import math

EARTH_RADIUS_MILES = 3958.7613
METERS_PER_MILE = 1609.344

US_STATE_NAME_TO_ABBR = {
    'alabama': 'AL', 'alaska': 'AK', 'arizona': 'AZ', 'arkansas': 'AR',
    'california': 'CA', 'colorado': 'CO', 'connecticut': 'CT', 'delaware': 'DE',
    'district of columbia': 'DC', 'florida': 'FL', 'georgia': 'GA', 'hawaii': 'HI',
    'idaho': 'ID', 'illinois': 'IL', 'indiana': 'IN', 'iowa': 'IA',
    'kansas': 'KS', 'kentucky': 'KY', 'louisiana': 'LA', 'maine': 'ME',
    'maryland': 'MD', 'massachusetts': 'MA', 'michigan': 'MI', 'minnesota': 'MN',
    'mississippi': 'MS', 'missouri': 'MO', 'montana': 'MT', 'nebraska': 'NE',
    'nevada': 'NV', 'new hampshire': 'NH', 'new jersey': 'NJ', 'new mexico': 'NM',
    'new york': 'NY', 'north carolina': 'NC', 'north dakota': 'ND', 'ohio': 'OH',
    'oklahoma': 'OK', 'oregon': 'OR', 'pennsylvania': 'PA', 'rhode island': 'RI',
    'south carolina': 'SC', 'south dakota': 'SD', 'tennessee': 'TN', 'texas': 'TX',
    'utah': 'UT', 'vermont': 'VT', 'virginia': 'VA', 'washington': 'WA',
    'west virginia': 'WV', 'wisconsin': 'WI', 'wyoming': 'WY',
}
US_STATE_ABBRS = set(US_STATE_NAME_TO_ABBR.values())


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in statute miles between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi * 0.5) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda * 0.5) ** 2
    )
    return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def point_to_segment_miles(
    plat: float,
    plon: float,
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> tuple[float, float]:
    """
    Compute perpendicular distance (miles) from point P to segment AB, and
    the clamped projection fraction t in [0.0, 1.0] along AB.
    Uses local equirectangular projection around segment midpoint.
    """
    mid_lat_rad = math.radians((lat1 + lat2) * 0.5)
    miles_per_deg_lat = 69.055
    miles_per_deg_lon = 69.172 * math.cos(mid_lat_rad)

    ax, ay = 0.0, 0.0
    bx = (lon2 - lon1) * miles_per_deg_lon
    by = (lat2 - lat1) * miles_per_deg_lat
    px = (plon - lon1) * miles_per_deg_lon
    py = (plat - lat1) * miles_per_deg_lat

    seg_len_sq = bx * bx + by * by
    if seg_len_sq <= 1e-12:
        return math.hypot(px - ax, py - ay), 0.0

    t = max(0.0, min(1.0, (px * bx + py * by) / seg_len_sq))
    proj_x = t * bx
    proj_y = t * by
    return math.hypot(px - proj_x, py - proj_y), t


def is_within_usa(lat: float, lon: float, country_code: str | None = None) -> bool:
    """Validate whether coordinates (and optional ISO country code) lie within the USA."""
    if country_code is not None and country_code.strip().upper() not in ('US', 'USA', 'UNITED STATES'):
        return False

    # Continental US (CONUS)
    if 24.396308 <= lat <= 49.384358 and -125.0 <= lon <= -66.93457:
        return True
    # Alaska
    if 51.2 <= lat <= 71.5 and -179.2 <= lon <= -129.9:
        return True
    # Hawaii
    if 18.9 <= lat <= 22.3 and -160.3 <= lon <= -154.8:
        return True
    return False
