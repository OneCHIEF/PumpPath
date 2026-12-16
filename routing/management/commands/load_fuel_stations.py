"""Management command to load geocoded fuel stations into the database."""

import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from routing.models import FuelStation
from routing.services.corridor import invalidate_station_index

DEFAULT_DATA_PATH = Path(__file__).resolve().parents[2] / 'data' / 'stations_geocoded.json'


class Command(BaseCommand):
    help = 'Load geocoded OPIS fuel stations into the FuelStation table.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--path',
            type=str,
            default=str(DEFAULT_DATA_PATH),
            help='Path to stations_geocoded.json',
        )
        parser.add_argument(
            '--refresh',
            action='store_true',
            help='Delete existing stations before loading.',
        )

    def handle(self, *args, **options):
        data_path = Path(options['path'])
        if not data_path.exists():
            raise CommandError(f'Station data file not found: {data_path}')

        with data_path.open('r', encoding='utf-8') as f:
            records = json.load(f)

        stations = [
            FuelStation(
                opis_id=int(rec['opis_id']),
                name=rec['name'],
                address=rec['address'],
                city=rec['city'],
                state=rec['state'],
                country=rec.get('country', 'US'),
                rack_id=int(rec['rack_id']),
                retail_price=Decimal(str(rec['retail_price'])),
                latitude=float(rec['latitude']),
                longitude=float(rec['longitude']),
            )
            for rec in records
        ]

        with transaction.atomic():
            if options['refresh']:
                FuelStation.objects.all().delete()
            FuelStation.objects.bulk_create(
                stations,
                batch_size=1000,
                update_conflicts=True,
                unique_fields=['opis_id'],
                update_fields=[
                    'name',
                    'address',
                    'city',
                    'state',
                    'country',
                    'rack_id',
                    'retail_price',
                    'latitude',
                    'longitude',
                ],
            )

        invalidate_station_index()
        self.stdout.write(
            self.style.SUCCESS(f'Successfully loaded {len(stations)} fuel stations into database.')
        )
