"""Provably optimal fuel-stop selection solver for the Gas Station Problem."""

from dataclasses import dataclass

from routing.exceptions import InfeasibleFuelRouteError
from routing.services.corridor import CorridorStation


@dataclass(frozen=True)
class FuelStopPlan:
    stop_number: int
    opis_id: int
    station_name: str
    address: str
    city: str
    state: str
    retail_price_per_gallon: float
    latitude: float
    longitude: float
    distance_from_start_miles: float
    distance_from_previous_stop_miles: float
    detour_miles: float
    fuel_before_stop_gallons: float
    gallons_purchased: float
    fuel_after_stop_gallons: float
    cost_usd: float


@dataclass(frozen=True)
class OptimizationResult:
    fuel_stops: list[FuelStopPlan]
    total_fuel_cost_usd: float
    total_gallons_purchased: float
    total_gallons_consumed: float
    average_price_per_gallon: float | None
    estimated_full_trip_fuel_cost_usd: float
    savings_vs_worst_case_usd: float
    candidate_stations_considered: int


def _simulate_from_first_stop(
    first_idx: int,
    stations: list[CorridorStation],
    total_distance_miles: float,
    max_range_miles: float,
    mpg: float,
) -> tuple[float, list[tuple[int, float, float, float]]] | None:
    """
    Run the exact greedy lookahead policy starting from `first_idx` (reached on
    the initial full tank). Returns (total_cost, [(idx, before_gal, buy_gal, after_gal), ...])
    or None if infeasible.
    """
    tank_capacity = max_range_miles / mpg
    n = len(stations)

    curr = first_idx
    fuel_gal = tank_capacity - (stations[curr].distance_from_start_miles / mpg)
    if fuel_gal < -1e-9:
        return None
    fuel_gal = max(0.0, fuel_gal)

    total_cost = 0.0
    actions: list[tuple[int, float, float, float]] = []

    while True:
        curr_d = stations[curr].distance_from_start_miles
        curr_p = stations[curr].station.retail_price

        # Find nearest reachable strictly cheaper station
        next_cheaper: int | None = None
        cheapest_reachable: int | None = None
        cheapest_reachable_price = float('inf')

        for j in range(curr + 1, n):
            dist_j = stations[j].distance_from_start_miles - curr_d
            if dist_j > max_range_miles + 1e-9:
                break
            p_j = stations[j].station.retail_price
            if p_j < curr_p - 1e-9 and next_cheaper is None:
                next_cheaper = j
                break
            if dist_j > 1e-9 and p_j < cheapest_reachable_price:
                cheapest_reachable_price = p_j
                cheapest_reachable = j

        if next_cheaper is not None:
            needed_gal = (stations[next_cheaper].distance_from_start_miles - curr_d) / mpg
            buy_gal = max(0.0, needed_gal - fuel_gal)
            if buy_gal > 1e-6:
                actions.append((curr, fuel_gal, buy_gal, fuel_gal + buy_gal))
                total_cost += buy_gal * curr_p
            fuel_gal = max(0.0, fuel_gal + buy_gal - needed_gal)
            curr = next_cheaper
            continue

        # No reachable station is cheaper than current station
        if total_distance_miles - curr_d <= max_range_miles + 1e-9:
            needed_gal = max(0.0, (total_distance_miles - curr_d) / mpg)
            buy_gal = max(0.0, needed_gal - fuel_gal)
            if buy_gal > 1e-6:
                actions.append((curr, fuel_gal, buy_gal, fuel_gal + buy_gal))
                total_cost += buy_gal * curr_p
            return total_cost, actions

        # Must fill tank to capacity and advance to cheapest reachable station
        if cheapest_reachable is None:
            return None

        buy_gal = max(0.0, tank_capacity - fuel_gal)
        if buy_gal > 1e-6:
            actions.append((curr, fuel_gal, buy_gal, tank_capacity))
            total_cost += buy_gal * curr_p
        dist_next = stations[cheapest_reachable].distance_from_start_miles - curr_d
        fuel_gal = max(0.0, tank_capacity - (dist_next / mpg))
        curr = cheapest_reachable


def optimize_fuel_stops(
    total_distance_miles: float,
    stations_along_route: list[CorridorStation],
    max_range_miles: float = 500.0,
    mpg: float = 10.0,
) -> OptimizationResult:
    """
    Compute the globally minimum-cost sequence of fuel stops along a route.
    Assumes the vehicle starts with a full tank (max_range_miles) and achieves `mpg`.
    """
    total_gallons_consumed = total_distance_miles / mpg

    if total_distance_miles <= max_range_miles + 1e-9:
        avg_corridor_price = (
            sum(s.station.retail_price for s in stations_along_route) / len(stations_along_route)
            if stations_along_route
            else 0.0
        )
        return OptimizationResult(
            fuel_stops=[],
            total_fuel_cost_usd=0.0,
            total_gallons_purchased=0.0,
            total_gallons_consumed=round(total_gallons_consumed, 4),
            average_price_per_gallon=None,
            estimated_full_trip_fuel_cost_usd=round(total_gallons_consumed * avg_corridor_price, 2),
            savings_vs_worst_case_usd=0.0,
            candidate_stations_considered=len(stations_along_route),
        )

    # Filter stations strictly within (0, total_distance_miles)
    candidates = [
        s for s in stations_along_route
        if 0.0 < s.distance_from_start_miles < total_distance_miles
    ]
    if not candidates:
        raise InfeasibleFuelRouteError(
            f'No fuel stations found along the {total_distance_miles:.1f}-mile route '
            f'(vehicle range is {max_range_miles:.0f} miles).'
        )

    best_cost = float('inf')
    best_actions: list[tuple[int, float, float, float]] | None = None

    for idx, cs in enumerate(candidates):
        if cs.distance_from_start_miles > max_range_miles + 1e-9:
            break
        sim = _simulate_from_first_stop(
            idx, candidates, total_distance_miles, max_range_miles, mpg
        )
        if sim is not None:
            cost, actions = sim
            if cost < best_cost:
                best_cost = cost
                best_actions = actions

    if best_actions is None:
        raise InfeasibleFuelRouteError(
            f'Route of {total_distance_miles:.1f} miles cannot be completed with a '
            f'{max_range_miles:.0f}-mile range given available stations along the corridor.'
        )

    fuel_stops: list[FuelStopPlan] = []
    prev_mile = 0.0
    total_gal_purchased = 0.0

    for stop_num, (idx, before_gal, buy_gal, after_gal) in enumerate(best_actions, start=1):
        cs = candidates[idx]
        st = cs.station
        stop_cost = buy_gal * st.retail_price
        total_gal_purchased += buy_gal
        fuel_stops.append(
            FuelStopPlan(
                stop_number=stop_num,
                opis_id=st.opis_id,
                station_name=st.name,
                address=st.address,
                city=st.city,
                state=st.state,
                retail_price_per_gallon=round(st.retail_price, 4),
                latitude=st.latitude,
                longitude=st.longitude,
                distance_from_start_miles=round(cs.distance_from_start_miles, 2),
                distance_from_previous_stop_miles=round(cs.distance_from_start_miles - prev_mile, 2),
                detour_miles=round(cs.detour_miles, 2),
                fuel_before_stop_gallons=round(before_gal, 3),
                gallons_purchased=round(buy_gal, 3),
                fuel_after_stop_gallons=round(after_gal, 3),
                cost_usd=round(stop_cost, 2),
            )
        )
        prev_mile = cs.distance_from_start_miles

    exact_total_cost = sum(s.cost_usd for s in fuel_stops)
    avg_price = (
        exact_total_cost / total_gal_purchased if total_gal_purchased > 0 else None
    )
    max_corridor_price = max(s.station.retail_price for s in candidates)
    worst_case_cost = total_gal_purchased * max_corridor_price
    savings = max(0.0, worst_case_cost - exact_total_cost)

    est_full_trip = (
        total_gallons_consumed * avg_price if avg_price is not None else 0.0
    )

    return OptimizationResult(
        fuel_stops=fuel_stops,
        total_fuel_cost_usd=round(exact_total_cost, 2),
        total_gallons_purchased=round(total_gal_purchased, 3),
        total_gallons_consumed=round(total_gallons_consumed, 3),
        average_price_per_gallon=round(avg_price, 4) if avg_price is not None else None,
        estimated_full_trip_fuel_cost_usd=round(est_full_trip, 2),
        savings_vs_worst_case_usd=round(savings, 2),
        candidate_stations_considered=len(candidates),
    )
