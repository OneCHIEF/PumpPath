"""High-speed spatial grid index for matching fuel stations along a route corridor."""

import json
import math
import threading
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from routing.models import FuelStation
from routing.services.geo import point_to_segment_miles

GRID_SIZE_DEG = 0.25  # ~17.25 miles latitude per cell
STATIONS_FALLBACK_PATH = Path(__file__).resolve().parents[1] / 'data' / 'stations_geocoded.json'


@dataclass(frozen=True)
class IndexedStation:
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    rack_id: int
    retail_price: float
    latitude: float
    longitude: float


@dataclass(frozen=True)
class CorridorStation:
    station: IndexedStation
    distance_from_start_miles: float
    detour_miles: float


_INDEX_LOCK = threading.Lock()
_SPATIAL_GRID: dict[tuple[int, int], list[IndexedStation]] | None = None


def invalidate_station_index() -> None:
    """Clear the in-memory spatial index (e.g. after reloading station data)."""
    global _SPATIAL_GRID
    with _INDEX_LOCK:
        _SPATIAL_GRID = None


def _cell_for(lat: float, lon: float) -> tuple[int, int]:
    return (math.floor(lat / GRID_SIZE_DEG), math.floor(lon / GRID_SIZE_DEG))


def _build_spatial_grid() -> dict[tuple[int, int], list[IndexedStation]]:
    grid: dict[tuple[int, int], list[IndexedStation]] = defaultdict(list)
    qs = FuelStation.objects.filter(country='US').values_list(
        'opis_id',
        'name',
        'address',
        'city',
        'state',
        'rack_id',
        'retail_price',
        'latitude',
        'longitude',
    )
    count = 0
    for row in qs:
        st = IndexedStation(
            opis_id=int(row[0]),
            name=row[1],
            address=row[2],
            city=row[3],
            state=row[4],
            rack_id=int(row[5]),
            retail_price=float(row[6]),
            latitude=float(row[7]),
            longitude=float(row[8]),
        )
        grid[_cell_for(st.latitude, st.longitude)].append(st)
        count += 1

    if count == 0 and STATIONS_FALLBACK_PATH.exists():
        with STATIONS_FALLBACK_PATH.open('r', encoding='utf-8') as f:
            for rec in json.load(f):
                if rec.get('country', 'US') != 'US':
                    continue
                st = IndexedStation(
                    opis_id=int(rec['opis_id']),
                    name=rec['name'],
                    address=rec['address'],
                    city=rec['city'],
                    state=rec['state'],
                    rack_id=int(rec['rack_id']),
                    retail_price=float(rec['retail_price']),
                    latitude=float(rec['latitude']),
                    longitude=float(rec['longitude']),
                )
                grid[_cell_for(st.latitude, st.longitude)].append(st)
    return dict(grid)


def get_spatial_grid() -> dict[tuple[int, int], list[IndexedStation]]:
    global _SPATIAL_GRID
    if _SPATIAL_GRID is not None:
        return _SPATIAL_GRID
    with _INDEX_LOCK:
        if _SPATIAL_GRID is None:
            _SPATIAL_GRID = _build_spatial_grid()
    return _SPATIAL_GRID


def find_corridor_stations(
    coordinates: list[tuple[float, float]],
    cumulative_miles: list[float],
    corridor_miles: float = 15.0,
) -> list[CorridorStation]:
    """
    Find all US fuel stations within `corridor_miles` of the route polyline,
    projected onto their closest route milepost and sorted by distance from start.
    """
    if len(coordinates) < 2:
        return []

    grid = get_spatial_grid()
    cell_radius = max(1, math.ceil(corridor_miles / 12.0))

    # Bucket route segment indices by grid cell so each station only checks nearby segments
    segment_cells: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i in range(len(coordinates) - 1):
        lat1, lon1 = coordinates[i]
        lat2, lon2 = coordinates[i + 1]
        c1 = _cell_for(lat1, lon1)
        c2 = _cell_for(lat2, lon2)
        cm = _cell_for((lat1 + lat2) * 0.5, (lon1 + lon2) * 0.5)
        for c in {c1, c2, cm}:
            segment_cells[c].append(i)

    # Collect unique candidate stations near any route cell
    candidate_stations: dict[int, IndexedStation] = {}
    for cx, cy in segment_cells.keys():
        for dx in range(-cell_radius, cell_radius + 1):
            for dy in range(-cell_radius, cell_radius + 1):
                for st in grid.get((cx + dx, cy + dy), ()):
                    candidate_stations[st.opis_id] = st

    matched: list[CorridorStation] = []
    for st in candidate_stations.values():
        scx, scy = _cell_for(st.latitude, st.longitude)
        nearby_segments: set[int] = set()
        for dx in range(-cell_radius, cell_radius + 1):
            for dy in range(-cell_radius, cell_radius + 1):
                for seg_idx in segment_cells.get((scx + dx, scy + dy), ()):
                    nearby_segments.add(seg_idx)

        best_dist = float('inf')
        best_milepost = 0.0
        for seg_idx in nearby_segments:
            lat1, lon1 = coordinates[seg_idx]
            lat2, lon2 = coordinates[seg_idx + 1]
            dist_mi, t = point_to_segment_miles(
                st.latitude, st.longitude, lat1, lon1, lat2, lon2
            )
            if dist_mi < best_dist:
                best_dist = dist_mi
                seg_start_mi = cumulative_miles[seg_idx]
                seg_end_mi = cumulative_miles[seg_idx + 1]
                best_milepost = seg_start_mi + t * (seg_end_mi - seg_start_mi)

        if best_dist <= corridor_miles:
            matched.append(
                CorridorStation(
                    station=st,
                    distance_from_start_miles=best_milepost,
                    detour_miles=best_dist,
                )
            )

    matched.sort(key=lambda cs: (cs.distance_from_start_miles, cs.station.retail_price))
    return matched
