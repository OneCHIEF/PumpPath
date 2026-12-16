"""Unit tests for the PumpPath fuel-stop optimization solver."""

import pytest

from routing.exceptions import InfeasibleFuelRouteError
from routing.services.corridor import CorridorStation, IndexedStation
from routing.services.optimizer import optimize_fuel_stops


def _make_station(opis_id: int, milepost: float, price: float, state: str = 'IL') -> CorridorStation:
    return CorridorStation(
        station=IndexedStation(
            opis_id=opis_id,
            name=f'Station {opis_id}',
            address=f'I-80 Exit {opis_id}',
            city='Testville',
            state=state,
            rack_id=100,
            retail_price=price,
            latitude=41.0,
            longitude=-88.0,
        ),
        distance_from_start_miles=milepost,
        detour_miles=0.5,
    )


def test_short_route_within_range_requires_zero_stops():
    stations = [_make_station(1, 200.0, 3.25)]
    result = optimize_fuel_stops(450.0, stations, max_range_miles=500.0, mpg=10.0)
    assert result.fuel_stops == []
    assert result.total_fuel_cost_usd == 0.0
    assert result.total_gallons_purchased == 0.0
    assert result.total_gallons_consumed == 45.0


def test_buys_just_enough_to_reach_cheaper_station():
    # Total 750 mi. Start with 500 mi tank.
    # Station 1 at 300 mi ($4.00/gal) -> arrives with 20 gal (200 mi left).
    # Station 2 at 450 mi ($3.00/gal) -> 150 mi away, already have 200 mi, OR if Station 2 is at 550 mi:
    # Let's put Station 1 at 400 mi ($4.00, arrives with 10 gal = 100 mi),
    # Station 2 at 600 mi ($3.00, 200 mi from S1, needs 20 gal -> buys 10 gal at S1!),
    # Finish at 750 mi (150 mi from S2 -> buys 15 gal at S2!).
    stations = [
        _make_station(1, 400.0, 4.00),
        _make_station(2, 600.0, 3.00),
    ]
    result = optimize_fuel_stops(750.0, stations, max_range_miles=500.0, mpg=10.0)
    assert len(result.fuel_stops) == 2
    assert result.fuel_stops[0].opis_id == 1
    assert result.fuel_stops[0].gallons_purchased == pytest.approx(10.0, abs=1e-3)
    assert result.fuel_stops[1].opis_id == 2
    assert result.fuel_stops[1].gallons_purchased == pytest.approx(15.0, abs=1e-3)
    assert result.total_fuel_cost_usd == pytest.approx(10.0 * 4.00 + 15.0 * 3.00, abs=0.01)


def test_fills_tank_at_cheapest_station_when_no_cheaper_ahead():
    # Total 1100 mi.
    # S1 at 400 mi ($3.00) -> cheapest in next 500 mi! Should fill to 50 gal (buy 40 gal).
    # S2 at 800 mi ($4.50) -> arrives with 10 gal (100 mi), needs 300 mi (30 gal) to finish -> buys 20 gal.
    stations = [
        _make_station(1, 400.0, 3.00),
        _make_station(2, 800.0, 4.50),
    ]
    result = optimize_fuel_stops(1100.0, stations, max_range_miles=500.0, mpg=10.0)
    assert len(result.fuel_stops) == 2
    assert result.fuel_stops[0].gallons_purchased == pytest.approx(40.0, abs=1e-3)
    assert result.fuel_stops[1].gallons_purchased == pytest.approx(20.0, abs=1e-3)
    assert result.total_fuel_cost_usd == pytest.approx(40.0 * 3.00 + 20.0 * 4.50, abs=0.01)


def test_infeasible_gap_raises_error():
    stations = [
        _make_station(1, 200.0, 3.50),
        _make_station(2, 800.0, 3.50),  # 600 mi gap > 500 mi range
    ]
    with pytest.raises(InfeasibleFuelRouteError):
        optimize_fuel_stops(1000.0, stations, max_range_miles=500.0, mpg=10.0)
