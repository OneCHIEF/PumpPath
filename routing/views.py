"""API views and web endpoints for PumpPath."""

import time
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.models import FuelStation
from routing.serializers import RouteRequestSerializer
from routing.services.planner import plan_fuel_optimal_route


def home_view(request):
    """Render the interactive PumpPath Route Planner UI."""
    return render(
        request,
        'routing/index.html',
        {'mapbox_access_token': settings.PUMPPATH['MAPBOX_ACCESS_TOKEN']},
    )


def docs_view(request):
    """Render Swagger UI for the PumpPath OpenAPI 3.0 specification."""
    return render(request, 'routing/docs.html')


class HealthCheckView(APIView):
    """Liveness and readiness check reporting DB, station dataset, and cache health."""

    authentication_classes = []
    permission_classes = []

    def get(self, request: Request) -> Response:
        db_ok = True
        station_count = 0
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
            station_count = FuelStation.objects.count()
        except Exception:
            db_ok = False

        cache_ok = True
        try:
            cache.set('pumppath:health', 'ok', timeout=10)
            cache_ok = cache.get('pumppath:health') == 'ok'
        except Exception:
            cache_ok = False

        healthy = db_ok and cache_ok and station_count > 0
        return Response(
            {
                'status': 'healthy' if healthy else 'degraded',
                'service': 'pumppath',
                'version': '1.0.0',
                'checks': {
                    'database': 'ok' if db_ok else 'error',
                    'cache': 'ok' if cache_ok else 'error',
                    'fuel_stations_loaded': station_count,
                },
            },
            status=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class RouteOptimizeView(APIView):
    """
    Compute the fuel-optimal driving route and stop schedule between two US locations.
    Supports both POST (JSON body) and GET (query parameters).
    """

    authentication_classes = []
    permission_classes = []

    def _handle(self, data: dict[str, Any], request: Request) -> Response:
        t0 = time.perf_counter()
        serializer = RouteRequestSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        map_base_url = request.build_absolute_uri('/api/v1/route/map/')
        plan = plan_fuel_optimal_route(
            start_input=validated['start'],
            finish_input=validated['finish'],
            vehicle_range_miles=validated['vehicle_range_miles'],
            mpg=validated['mpg'],
            corridor_miles=validated['corridor_miles'],
            include_full_geometry=validated['include_full_geometry'],
            map_base_url=map_base_url,
        )
        plan['meta'] = {
            'compute_time_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        }
        return Response(plan, status=status.HTTP_200_OK)

    def post(self, request: Request) -> Response:
        return self._handle(request.data, request)

    def get(self, request: Request) -> Response:
        params = {k: v for k, v in request.query_params.items()}
        return self._handle(params, request)


class RouteMapView(APIView):
    """Render an interactive Leaflet HTML map for a given start/finish route."""

    authentication_classes = []
    permission_classes = []

    def get(self, request: Request):
        params = {k: v for k, v in request.query_params.items()}
        serializer = RouteRequestSerializer(data=params)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        plan = plan_fuel_optimal_route(
            start_input=validated['start'],
            finish_input=validated['finish'],
            vehicle_range_miles=validated['vehicle_range_miles'],
            mpg=validated['mpg'],
            corridor_miles=validated['corridor_miles'],
            include_full_geometry=True,
            map_base_url=request.build_absolute_uri('/api/v1/route/map/'),
        )
        return render(
            request,
            'routing/route_map.html',
            {
                'plan': plan,
                'mapbox_access_token': settings.PUMPPATH['MAPBOX_ACCESS_TOKEN'],
            },
        )


class StationListView(APIView):
    """Filterable endpoint to inspect loaded OPIS fuel stations."""

    authentication_classes = []
    permission_classes = []

    def get(self, request: Request) -> Response:
        qs = FuelStation.objects.filter(country='US')
        state = request.query_params.get('state')
        city = request.query_params.get('city')
        max_price = request.query_params.get('max_price')

        if state:
            qs = qs.filter(state__iexact=state.strip())
        if city:
            qs = qs.filter(city__icontains=city.strip())
        if max_price:
            try:
                qs = qs.filter(retail_price__lte=float(max_price))
            except ValueError:
                return Response(
                    {'error': {'code': 'INVALID_PARAM', 'message': 'max_price must be numeric.'}},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            limit = max(1, min(200, int(request.query_params.get('limit', 50))))
            offset = max(0, int(request.query_params.get('offset', 0)))
        except ValueError:
            return Response(
                {'error': {'code': 'INVALID_PARAM', 'message': 'limit and offset must be integers.'}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        total = qs.count()
        items = list(
            qs.values(
                'opis_id',
                'name',
                'address',
                'city',
                'state',
                'rack_id',
                'retail_price',
                'latitude',
                'longitude',
            )[offset : offset + limit]
        )
        for item in items:
            item['retail_price'] = float(item['retail_price'])

        return Response(
            {
                'count': total,
                'limit': limit,
                'offset': offset,
                'results': items,
            },
            status=status.HTTP_200_OK,
        )


def openapi_schema_view(request):
    """Serve OpenAPI 3.0.3 JSON specification for PumpPath."""
    server_url = request.build_absolute_uri('/').rstrip('/')
    schema = {
        'openapi': '3.0.3',
        'info': {
            'title': 'PumpPath API',
            'version': '1.0.0',
            'description': (
                'High-speed Django REST API for fuel-optimal USA route planning. '
                'Computes the driving route (single OSRM call) and globally minimum-cost '
                'fuel stops from the OPIS truckstop dataset.'
            ),
        },
        'servers': [{'url': server_url}],
        'paths': {
            '/api/v1/health/': {
                'get': {
                    'summary': 'Health Check',
                    'responses': {'200': {'description': 'Service is healthy'}},
                }
            },
            '/api/v1/route/': {
                'post': {
                    'summary': 'Optimize Fuel Route (POST)',
                    'requestBody': {
                        'required': True,
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['start', 'finish'],
                                    'properties': {
                                        'start': {'type': 'string', 'example': 'Chicago, IL'},
                                        'finish': {'type': 'string', 'example': 'Los Angeles, CA'},
                                        'vehicle_range_miles': {'type': 'number', 'default': 500.0},
                                        'mpg': {'type': 'number', 'default': 10.0},
                                        'corridor_miles': {'type': 'number', 'default': 15.0},
                                        'include_full_geometry': {'type': 'boolean', 'default': True},
                                    },
                                }
                            }
                        },
                    },
                    'responses': {
                        '200': {'description': 'Optimal route, fuel stops, cost summary, and GeoJSON map'},
                        '400': {'description': 'Validation error or non-USA location'},
                        '422': {'description': 'No drivable route or infeasible fuel corridor'},
                    },
                },
                'get': {
                    'summary': 'Optimize Fuel Route (GET)',
                    'parameters': [
                        {'name': 'start', 'in': 'query', 'required': True, 'schema': {'type': 'string', 'example': 'Chicago, IL'}},
                        {'name': 'finish', 'in': 'query', 'required': True, 'schema': {'type': 'string', 'example': 'Dallas, TX'}},
                        {'name': 'vehicle_range_miles', 'in': 'query', 'schema': {'type': 'number', 'default': 500.0}},
                        {'name': 'mpg', 'in': 'query', 'schema': {'type': 'number', 'default': 10.0}},
                        {'name': 'corridor_miles', 'in': 'query', 'schema': {'type': 'number', 'default': 15.0}},
                    ],
                    'responses': {'200': {'description': 'Optimal route and fuel stops'}},
                },
            },
            '/api/v1/route/map/': {
                'get': {
                    'summary': 'Interactive HTML Map of Optimal Route',
                    'parameters': [
                        {'name': 'start', 'in': 'query', 'required': True, 'schema': {'type': 'string', 'example': 'Chicago, IL'}},
                        {'name': 'finish', 'in': 'query', 'required': True, 'schema': {'type': 'string', 'example': 'Dallas, TX'}},
                    ],
                    'responses': {'200': {'description': 'HTML Leaflet map'}},
                }
            },
            '/api/v1/stations/': {
                'get': {
                    'summary': 'List & Filter Fuel Stations',
                    'parameters': [
                        {'name': 'state', 'in': 'query', 'schema': {'type': 'string', 'example': 'TX'}},
                        {'name': 'city', 'in': 'query', 'schema': {'type': 'string', 'example': 'Dallas'}},
                        {'name': 'max_price', 'in': 'query', 'schema': {'type': 'number', 'example': 3.25}},
                        {'name': 'limit', 'in': 'query', 'schema': {'type': 'integer', 'default': 50}},
                        {'name': 'offset', 'in': 'query', 'schema': {'type': 'integer', 'default': 0}},
                    ],
                    'responses': {'200': {'description': 'Paginated station list'}},
                }
            },
        },
    }
    return JsonResponse(schema)
