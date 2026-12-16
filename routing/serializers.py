"""DRF serializers for PumpPath request validation and API documentation."""

from rest_framework import serializers


class LocationField(serializers.Field):
    """Accepts either a non-empty location string or a {lat, lon} object."""

    def to_internal_value(self, data):
        if isinstance(data, str):
            cleaned = data.strip()
            if not cleaned:
                raise serializers.ValidationError('Location string cannot be empty.')
            if len(cleaned) > 250:
                raise serializers.ValidationError('Location string cannot exceed 250 characters.')
            return cleaned
        if isinstance(data, dict):
            if 'lat' not in data or 'lon' not in data:
                raise serializers.ValidationError('Coordinate object must include "lat" and "lon".')
            try:
                lat = float(data['lat'])
                lon = float(data['lon'])
            except (TypeError, ValueError) as exc:
                raise serializers.ValidationError('"lat" and "lon" must be valid numbers.') from exc
            return {'lat': lat, 'lon': lon}
        raise serializers.ValidationError('Must be a location string or a {"lat": ..., "lon": ...} object.')

    def to_representation(self, value):
        return value


class RouteRequestSerializer(serializers.Serializer):
    """Validates route planning requests."""

    start = LocationField(
        help_text='Start location within the USA (e.g. "Chicago, IL", address, or {"lat": 41.88, "lon": -87.63}).'
    )
    finish = LocationField(
        help_text='Finish location within the USA (e.g. "Los Angeles, CA", address, or {"lat": 34.05, "lon": -118.24}).'
    )
    vehicle_range_miles = serializers.FloatField(
        required=False,
        default=500.0,
        min_value=50.0,
        max_value=2000.0,
        help_text='Maximum vehicle driving range on a full tank in miles (default: 500).',
    )
    mpg = serializers.FloatField(
        required=False,
        default=10.0,
        min_value=1.0,
        max_value=150.0,
        help_text='Vehicle fuel efficiency in miles per gallon (default: 10).',
    )
    corridor_miles = serializers.FloatField(
        required=False,
        default=15.0,
        min_value=1.0,
        max_value=50.0,
        help_text='Maximum perpendicular distance from route to consider fuel stations (default: 15 miles).',
    )
    include_full_geometry = serializers.BooleanField(
        required=False,
        default=True,
        help_text='Include route LineString geometry in GeoJSON output (default: true).',
    )
