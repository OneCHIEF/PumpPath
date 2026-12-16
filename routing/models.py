"""Database models for PumpPath fuel stations."""

from django.db import models


class FuelStation(models.Model):
    """Represents a deduplicated OPIS fuel station with geocoded coordinates."""

    opis_id = models.PositiveIntegerField(unique=True, db_index=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=120, db_index=True)
    state = models.CharField(max_length=8, db_index=True)
    country = models.CharField(max_length=4, default='US', db_index=True)
    rack_id = models.PositiveIntegerField()
    retail_price = models.DecimalField(max_digits=10, decimal_places=6, db_index=True)
    latitude = models.FloatField(db_index=True)
    longitude = models.FloatField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['retail_price', 'opis_id']
        indexes = [
            models.Index(fields=['country', 'latitude', 'longitude'], name='idx_station_geo'),
            models.Index(fields=['state', 'city'], name='idx_station_state_city'),
        ]

    def __str__(self) -> str:
        return f'{self.name} ({self.city}, {self.state}) - ${self.retail_price}/gal'
