"""URL routing for the PumpPath routing app."""

from django.urls import path

from routing.views import (
    HealthCheckView,
    RouteMapView,
    RouteOptimizeView,
    StationListView,
    docs_view,
    home_view,
    openapi_schema_view,
)

urlpatterns = [
    path('', home_view, name='home'),
    path('docs/', docs_view, name='swagger-docs'),
    path('api/v1/health/', HealthCheckView.as_view(), name='health-check'),
    path('api/v1/route/', RouteOptimizeView.as_view(), name='route-optimize'),
    path('api/v1/route/map/', RouteMapView.as_view(), name='route-map'),
    path('api/v1/stations/', StationListView.as_view(), name='station-list'),
    path('api/v1/openapi.json', openapi_schema_view, name='openapi-schema'),
]
