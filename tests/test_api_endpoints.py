"""Integration tests for all PumpPath API and web endpoints."""

from unittest.mock import patch

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from routing.services.osrm import RouteResult


@pytest.fixture(scope='module')
def seeded_db(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        call_command('load_fuel_stations')


@pytest.mark.django_db
def test_health_and_docs_and_home(seeded_db):
    client = APIClient()

    home = client.get('/')
    assert home.status_code == 200
    assert b'PumpPath' in home.content

    docs = client.get('/docs/')
    assert docs.status_code == 200
    assert b'swagger-ui' in docs.content

    openapi = client.get('/api/v1/openapi.json')
    assert openapi.status_code == 200
    assert openapi.json()['openapi'] == '3.0.3'

    health = client.get('/api/v1/health/')
    assert health.status_code == 200
    data = health.json()
    assert data['status'] == 'healthy'
    assert data['checks']['fuel_stations_loaded'] == 6738


@pytest.mark.django_db
def test_stations_endpoint_filtering(seeded_db):
    client = APIClient()
    res = client.get('/api/v1/stations/?state=TX&max_price=3.00&limit=10')
    assert res.status_code == 200
    data = res.json()
    assert data['count'] > 0
    assert len(data['results']) <= 10
    for item in data['results']:
        assert item['state'] == 'TX'
        assert item['retail_price'] <= 3.00

    bad = client.get('/api/v1/stations/?max_price=abc')
    assert bad.status_code == 400
    assert bad.json()['error']['code'] == 'INVALID_PARAM'


@pytest.mark.django_db
def test_route_optimize_post_get_and_map(seeded_db):
    # Synthetic I-80/I-55 corridor from Chicago (41.88, -87.63) to Omaha (41.26, -95.93) ~ 470-600 mi
    # Let's use a 700-mile synthetic route through IA/NE so multiple stations match!
    mock_route = RouteResult(
        distance_miles=700.0,
        duration_seconds=36000.0,
        coordinates=[
            (41.8781, -87.6298),  # Chicago, IL
            (41.5236, -90.5776),  # Davenport, IA
            (41.5868, -93.6250),  # Des Moines, IA
            (41.2565, -95.9345),  # Omaha, NE
            (40.8136, -96.7026),  # Lincoln, NE
            (40.6994, -99.0817),  # Kearney, NE
        ],
        cumulative_miles=[0.0, 165.0, 330.0, 470.0, 530.0, 700.0],
        cache_hit=False,
    )

    client = APIClient()
    with patch('routing.services.planner.fetch_route', return_value=mock_route):
        post_res = client.post(
            '/api/v1/route/',
            {'start': 'Chicago, IL', 'finish': 'Kearney, NE'},
            format='json',
        )
        assert post_res.status_code == 200
        body = post_res.json()
        assert body['route']['distance_miles'] == 700.0
        assert body['route']['external_api_calls']['geocoding'] == 0
        assert body['route']['external_api_calls']['routing'] == 1
        assert body['fuel_summary']['fuel_stops_count'] >= 1
        assert body['fuel_summary']['total_fuel_cost_usd'] > 0
        assert body['route_map_geojson']['type'] == 'FeatureCollection'

        get_res = client.get('/api/v1/route/?start=Chicago,%20IL&finish=Kearney,%20NE')
        assert get_res.status_code == 200

        map_res = client.get('/api/v1/route/map/?start=Chicago,%20IL&finish=Kearney,%20NE')
        assert map_res.status_code == 200
        assert b'mapboxgl' in map_res.content.lower()


@pytest.mark.django_db
def test_route_validation_errors(seeded_db):
    client = APIClient()

    missing = client.post('/api/v1/route/', {'start': 'Chicago, IL'}, format='json')
    assert missing.status_code == 400
    assert 'error' in missing.json()

    outside_us = client.post(
        '/api/v1/route/',
        {'start': {'lat': 48.8566, 'lon': 2.3522}, 'finish': 'Chicago, IL'},
        format='json',
    )
    assert outside_us.status_code == 400
    assert outside_us.json()['error']['code'] == 'LOCATION_OUTSIDE_USA'
