"""Unit tests for geospatial helpers and USA-validated geocoding."""

import pytest

from routing.exceptions import LocationOutsideUSAError
from routing.services.geo import haversine_miles, is_within_usa, point_to_segment_miles
from routing.services.geocoder import geocode_location


def test_haversine_chicago_to_ny():
    # Chicago (41.8781, -87.6298) to NYC (40.7128, -74.0060) ~ 712 miles great-circle
    d = haversine_miles(41.8781, -87.6298, 40.7128, -74.0060)
    assert 705.0 < d < 725.0


def test_point_to_segment_projection():
    dist, t = point_to_segment_miles(41.0, -88.0, 41.0, -89.0, 41.0, -87.0)
    assert dist < 0.05
    assert t == pytest.approx(0.5, abs=0.02)


def test_is_within_usa():
    assert is_within_usa(41.8781, -87.6298, 'US') is True   # Chicago
    assert is_within_usa(61.2181, -149.9003, 'US') is True  # Anchorage, AK
    assert is_within_usa(21.3069, -157.8583, 'US') is True  # Honolulu, HI
    assert is_within_usa(51.5074, -0.1278, 'GB') is False   # London
    assert is_within_usa(43.6532, -79.3832, 'CA') is False  # Toronto


def test_local_gazetteer_zero_external_calls():
    loc1 = geocode_location('Chicago, IL')
    assert loc1.source == 'local_gazetteer'
    assert 41.8 < loc1.latitude < 42.0
    assert -87.8 < loc1.longitude < -87.5

    loc2 = geocode_location('Los Angeles, California')
    assert loc2.source == 'local_gazetteer'
    assert 33.9 < loc2.latitude < 34.2


def test_coordinate_parsing_and_usa_validation():
    loc = geocode_location('41.8781, -87.6298')
    assert loc.source == 'coordinates'
    assert loc.latitude == pytest.approx(41.8781)

    with pytest.raises(LocationOutsideUSAError):
        geocode_location({'lat': 48.8566, 'lon': 2.3522})  # Paris
