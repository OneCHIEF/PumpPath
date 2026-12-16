"""Django admin configuration for PumpPath."""

from django.contrib import admin

from routing.models import FuelStation


@admin.register(FuelStation)
class FuelStationAdmin(admin.ModelAdmin):
    list_display = (
        'opis_id',
        'name',
        'city',
        'state',
        'country',
        'retail_price',
        'latitude',
        'longitude',
    )
    list_filter = ('country', 'state')
    search_fields = ('opis_id', 'name', 'city', 'state', 'address')
    ordering = ('retail_price', 'opis_id')
    readonly_fields = ('created_at', 'updated_at')
